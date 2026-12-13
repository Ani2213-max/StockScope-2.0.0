package com.stockscope.app.data

import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonArray
import com.google.gson.JsonParser
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

interface ConnectionConfig {
    val baseUrl: String
    val apiKey: String
    val deviceId: String
}

class ApiException(message: String, val code: Int = 0) : Exception(message)

/** [fromCache] is true when the network failed and the last successful response is shown instead. */
data class ApiResult(val json: JsonElement, val fromCache: Boolean = false, val cachedAtMillis: Long? = null) {
    val obj: JsonObject get() = json.asObjOrNull() ?: JsonObject()
}

class ApiClient(
    private val config: ConnectionConfig,
    private val cacheDir: File?,
    private val http: OkHttpClient = defaultHttp(),
) {
    companion object {
        fun defaultHttp(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(75, TimeUnit.SECONDS)
            .callTimeout(90, TimeUnit.SECONDS)
            .retryOnConnectionFailure(true)
            .build()

        fun normalizeBase(raw: String): String {
            var s = raw.trim()
            if (s.isEmpty()) return s
            if (!s.startsWith("http://") && !s.startsWith("https://")) s = "https://$s"
            return if (s.endsWith("/")) s else "$s/"
        }

        private val JSON = "application/json; charset=utf-8".toMediaType()
    }

    private fun buildUrl(path: String, query: Map<String, String?>): okhttp3.HttpUrl {
        val base = normalizeBase(config.baseUrl).toHttpUrlOrNull()
            ?: throw ApiException("Backend URL is not valid. Check Settings.")
        val b = base.newBuilder().addPathSegments(path.trimStart('/'))
        query.forEach { (k, v) -> if (!v.isNullOrBlank()) b.addQueryParameter(k, v) }
        return b.build()
    }

    private fun request(url: okhttp3.HttpUrl): Request.Builder {
        val rb = Request.Builder().url(url).header("Accept", "application/json").header("X-Device-Id", config.deviceId)
        if (config.apiKey.isNotBlank()) { rb.header("X-API-Key", config.apiKey); rb.header("Authorization", "Bearer " + config.apiKey) }
        return rb
    }

    private fun cacheFile(url: okhttp3.HttpUrl): File? {
        val dir = cacheDir ?: return null
        val digest = MessageDigest.getInstance("SHA-256").digest((config.deviceId + url.toString()).toByteArray())
        return File(dir, "api_" + digest.joinToString("") { "%02x".format(it) }.take(32) + ".json")
    }

    private fun execute(req: Request): JsonElement {
        http.newCall(req).execute().use { resp ->
            val text = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                val detail = try {
                    val o = parseJson(text).asObjOrNull()
                    o.str("detail") ?: o.el("detail")?.toString()
                } catch (e: Exception) {
                    null
                }
                val msg = when (resp.code) {
                    401, 403 -> "The backend rejected the API key. Check Settings."
                    429 -> "Too many requests. Wait a moment and retry."
                    else -> detail ?: "Server error (${resp.code})"
                }
                throw ApiException(msg, resp.code)
            }
            return try {
                parseJson(text)
            } catch (e: Exception) {
                throw ApiException("The backend returned an unreadable response.")
            }
        }
    }

    /** Company-name and ticker search using Yahoo Finance directly; no StockScope backend or API key required. */
    suspend fun yahooSearch(query: String): ApiResult = withContext(Dispatchers.IO) {
        val term = query.trim().take(80)
        if (term.isBlank()) throw ApiException("Enter a company name or ticker.")
        val url = "https://query1.finance.yahoo.com/v1/finance/search".toHttpUrlOrNull()?.newBuilder()
            ?.addQueryParameter("q", term)?.addQueryParameter("quotesCount", "20")
            ?.addQueryParameter("newsCount", "0")?.addQueryParameter("enableFuzzyQuery", "true")?.build()
            ?: throw ApiException("Invalid search.")
        val req = Request.Builder().url(url).header("Accept", "application/json")
            .header("User-Agent", "Mozilla/5.0").get().build()
        try {
            http.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) throw ApiException("Yahoo Finance search unavailable (${resp.code}).")
                val root = JsonParser.parseString(body).asJsonObject
                val quotes = root.getAsJsonArray("quotes") ?: JsonArray()
                val results = JsonArray()
                val seen = mutableSetOf<String>()
                quotes.forEach { element ->
                    val q = element.asJsonObject
                    val symbol = q.get("symbol")?.asString?.uppercase() ?: return@forEach
                    val type = q.get("quoteType")?.asString ?: ""
                    if (type != "EQUITY" && type != "ETF") return@forEach
                    val exchange = q.get("exchDisp")?.asString ?: q.get("exchange")?.asString ?: ""
                    val isCanada = symbol.endsWith(".TO") || symbol.endsWith(".V") || symbol.endsWith(".CN") || symbol.endsWith(".NE") ||
                        exchange.contains("Toronto", true) || exchange.contains("Canadian", true) ||
                        exchange.contains("TSX", true) || exchange.contains("Cboe Canada", true)
                    val isUs = exchange.contains("Nasdaq", true) || exchange.contains("NYSE", true) ||
                        exchange.contains("New York", true) || exchange.contains("NYSE American", true) ||
                        exchange.contains("NYSE Arca", true) || exchange.contains("BATS", true) ||
                        exchange.contains("Cboe BZX", true) ||
                        exchange.uppercase() in setOf("NMS", "NGM", "NCM", "NYQ", "ASE", "PCX", "BTS", "NYS")
                    // Yahoo search can return securities from exchanges outside our supported markets.
                    // Do not silently mislabel those results as US listings.
                    if (!isCanada && !isUs) return@forEach
                    val name = q.get("longname")?.asString ?: q.get("shortname")?.asString ?: symbol
                    if (seen.add(symbol)) results.add(JsonObject().apply {
                        addProperty("symbol", symbol); addProperty("name", name); addProperty("exchange", exchange)
                        addProperty("market", if (isCanada) "CA" else "US"); addProperty("type", type)
                    })
                }
                val normalizedQuery = term.lowercase().replace(Regex("[^a-z0-9]"), "")
                // SanDisk is a company name, not its ticker. Keep the current Nasdaq symbol as a name alias.
                if (normalizedQuery.contains("sandisk") && seen.add("SNDK")) results.add(JsonObject().apply {
                    addProperty("symbol", "SNDK"); addProperty("name", "SanDisk Corporation")
                    addProperty("exchange", "Nasdaq Global Select Market"); addProperty("market", "US"); addProperty("type", "EQUITY")
                })
                val sorted = JsonArray()
                results.map { it.asJsonObject }.sortedWith(
                    compareByDescending<com.google.gson.JsonObject> { it.get("symbol").asString.equals(term, true) }
                        .thenByDescending { it.get("name").asString.equals(term, true) }
                ).forEach { sorted.add(it) }
                ApiResult(JsonObject().apply { add("results", sorted); addProperty("query", term); addProperty("source", "Yahoo Finance Search") })
            }
        } catch (e: IOException) {
            throw ApiException("Cannot reach Yahoo Finance search (${e.message ?: "network error"}).")
        } catch (e: ApiException) { throw e }
          catch (e: Exception) { throw ApiException("Could not read stock search results.") }
    }

    /** Direct quote fetch: no app backend hop; the detail screen refreshes it every five seconds. */
    suspend fun yahooQuote(symbol: String): ApiResult = withContext(Dispatchers.IO) {
        val ticker = symbol.trim().uppercase()
        val url = "https://query1.finance.yahoo.com/v8/finance/chart/$ticker".toHttpUrlOrNull()?.newBuilder()
            ?.addQueryParameter("range", "5d")?.addQueryParameter("interval", "1d")
            ?.addQueryParameter("includePrePost", "true")?.build()
            ?: throw ApiException("Invalid stock symbol.")
        val req = Request.Builder().url(url).header("Accept", "application/json")
            .header("User-Agent", "Mozilla/5.0").get().build()
        try {
            http.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) throw ApiException("Yahoo Finance quote unavailable (${resp.code}).")
                val root = parseJson(body).asObjOrNull() ?: throw ApiException("Yahoo Finance returned an unreadable quote.")
                val chart = root.obj("chart")
                val result = chart?.el("result")?.asArrOrNull()?.firstOrNull()?.asObjOrNull()
                    ?: throw ApiException(chart?.obj("error")?.str("description") ?: "No quote found for $ticker.")
                val meta = result.obj("meta") ?: throw ApiException("Yahoo Finance quote metadata unavailable.")
                val session = (meta.str("marketState") ?: "UNKNOWN").uppercase()
                val preMarket = session == "PRE"
                val postMarket = session == "POST"
                val preMarketPrice = if (preMarket) meta.num("preMarketPrice") else null
                val postMarketPrice = if (postMarket) meta.num("postMarketPrice") else null
                val usingExtendedHoursPrice = preMarketPrice != null || postMarketPrice != null
                val extendedSessionWithoutPrice = (preMarket || postMarket) && !usingExtendedHoursPrice
                val price = preMarketPrice ?: postMarketPrice ?: meta.num("regularMarketPrice")
                    ?: result.obj("indicators")?.el("quote")?.asArrOrNull()?.firstOrNull()?.asObjOrNull()
                        ?.el("close")?.asJsonArray?.lastOrNull()?.asDouble
                    ?: throw ApiException("No current price returned for $ticker.")
                val previous = meta.num("chartPreviousClose") ?: meta.num("previousClose")
                val asOf = when {
                    preMarketPrice != null -> meta.num("preMarketTime") ?: meta.num("regularMarketTime")
                    postMarketPrice != null -> meta.num("postMarketTime") ?: meta.num("regularMarketTime")
                    else -> meta.num("regularMarketTime")
                }
                val now = System.currentTimeMillis() / 1000.0
                val age = asOf?.let { ((now - it) / 60.0).coerceAtLeast(0.0) }
                val exchange = meta.str("fullExchangeName") ?: meta.str("exchangeName") ?: "Unknown exchange"
                val canadianListing = ticker.endsWith(".TO") || ticker.endsWith(".V") || ticker.endsWith(".CN") || ticker.endsWith(".NE")
                val yahooRealtimeVenue = canadianListing || exchange.contains("nasdaq", ignoreCase = true)
                val closed = session == "CLOSED"
                val status = when {
                    closed -> "last_close"
                    age == null -> "unknown"
                    age > 15 -> "stale"
                    extendedSessionWithoutPrice -> "extended_unavailable"
                    usingExtendedHoursPrice -> "extended_hours"
                    yahooRealtimeVenue && session == "REGULAR" -> "realtime"
                    else -> "delayed"
                }
                val label = when (status) {
                    "last_close" -> "Market closed: latest available price"
                    "stale" -> "Last reported trade is over 15 minutes old; quote may be stale or illiquid"
                    "realtime" -> "Yahoo lists $exchange as a real-time venue; timestamp is the last reported trade, not a streaming feed"
                    "extended_hours" -> "Extended-hours price supplied by Yahoo; spreads and liquidity can be thinner"
                    "extended_unavailable" -> "Pre/post-market session is active, but no extended-hours price was supplied; showing the regular-session price"
                    "unknown" -> "Quote timestamp unavailable; treat as delayed or stale"
                    else -> "Yahoo does not confirm real-time delivery for $exchange; treat as potentially delayed"
                }
                val change = previous?.let { price - it }
                val quote = JsonObject().apply {
                    addProperty("symbol", ticker); addProperty("price", price)
                    previous?.let { addProperty("previous_close", it) }
                    change?.let { addProperty("change", it); if (previous != null && previous != 0.0) addProperty("change_pct", it / previous * 100.0) }
                    meta.str("currency")?.let { addProperty("currency", it) }
                    asOf?.let { addProperty("as_of_utc", java.time.Instant.ofEpochSecond(it.toLong()).toString()) }
                    addProperty("retrieved_at_utc", java.time.Instant.now().toString())
                    age?.let { addProperty("age_minutes", it) }
                    addProperty("market_session", session); addProperty("data_status", status); addProperty("delay_label", label)
                    addProperty("quote_refresh_seconds", 5)
                    addProperty("provider", "Yahoo Finance chart API (direct from device)")
                    meta.num("regularMarketDayHigh")?.let { addProperty("day_high", it) }
                    meta.num("regularMarketDayLow")?.let { addProperty("day_low", it) }
                    meta.num("regularMarketVolume")?.let { addProperty("volume", it) }
                    addProperty("exchange", exchange)
                    meta.str("longName")?.let { addProperty("name", it) }
                }
                ApiResult(quote)
            }
        } catch (e: IOException) {
            throw ApiException("Cannot reach Yahoo Finance (${e.message ?: "network error"}).")
        }
    }
    suspend fun get(path: String, query: Map<String, String?> = emptyMap(), useCache: Boolean = true): ApiResult =
        withContext(Dispatchers.IO) {
            val url = buildUrl(path, query)
            val file = if (useCache) cacheFile(url) else null
            try {
                val json = execute(request(url).get().build())
                runCatching { file?.apply { parentFile?.mkdirs() }?.writeText(json.toString()) }
                ApiResult(json)
            } catch (e: IOException) {
                // Network failure only (never server/validation errors): fall back to the last good response, clearly flagged.
                val cached = file?.takeIf { it.exists() }
                if (cached != null) {
                    ApiResult(parseJson(cached.readText()), fromCache = true, cachedAtMillis = cached.lastModified())
                } else {
                    throw ApiException("Cannot reach the backend (${e.message ?: "network error"}). Check your connection and the backend URL in Settings.")
                }
            }
        }

    suspend fun post(path: String, body: JsonObject? = null): ApiResult = withContext(Dispatchers.IO) {
        val url = buildUrl(path, emptyMap())
        val rb = (body ?: JsonObject()).toString().toRequestBody(JSON)
        try {
            ApiResult(execute(request(url).post(rb).build()))
        } catch (e: IOException) {
            throw ApiException("Cannot reach the backend (${e.message ?: "network error"}).")
        }
    }

    suspend fun delete(path: String): ApiResult = withContext(Dispatchers.IO) {
        val url = buildUrl(path, emptyMap())
        try {
            ApiResult(execute(request(url).delete().build()))
        } catch (e: IOException) {
            throw ApiException("Cannot reach the backend (${e.message ?: "network error"}).")
        }
    }
}
