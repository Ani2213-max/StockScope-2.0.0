package com.stockscope.app.vm

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.stockscope.app.data.*
import com.stockscope.app.work.AlertScheduler
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.launch

sealed interface Load {
    data object Idle : Load
    data object Loading : Load
    data class Ok(val result: ApiResult) : Load { val obj: JsonObject get() = result.obj }
    data class Err(val message: String) : Load
}

data class StockChatLine(val role: String, val content: String)

data class StockChatState(
    val key: String? = null,
    val messages: List<StockChatLine> = emptyList(),
    val loading: Boolean = false,
    val error: String? = null,
    val positionContext: JsonObject? = null,
)

data class ScreenerFilters(
    val sector: String? = null,
    val verdicts: Set<String> = emptySet(),
    val risks: Set<String> = emptySet(),
    val capBands: Set<String> = emptySet(),
    val minScore: Float = 0f,
    val maxPrice: String = "",
    val budget: String = "",
    val minVolume: String = "",
    val minRevenueGrowth: String = "",
    val horizon: String? = null,
    val sort: String = "score",
)

class AppViewModel(app: Application) : AndroidViewModel(app) {
    val settings = SettingsStore(app)
    private val api = ApiClient(settings, app.cacheDir)

    val market = MutableStateFlow(settings.market)
    val home = MutableStateFlow<Load>(Load.Idle)
    val discover = MutableStateFlow<Load>(Load.Idle)
    val lowRisk = MutableStateFlow<Load>(Load.Idle)
    val screener = MutableStateFlow<Load>(Load.Idle)
    val filters = MutableStateFlow(ScreenerFilters())
    val watchlist = MutableStateFlow<Load>(Load.Idle)
    val portfolio = MutableStateFlow<Load>(Load.Idle)
    val alerts = MutableStateFlow<Load>(Load.Idle)
    val notifications = MutableStateFlow<Load>(Load.Idle)
    val scans = MutableStateFlow<Load>(Load.Idle)
    val detail = MutableStateFlow<Load>(Load.Idle)
    val liveQuote = MutableStateFlow<Load>(Load.Idle)
    val backtest = MutableStateFlow<Load>(Load.Idle)
    val sizing = MutableStateFlow<Load>(Load.Idle)
    val explain = MutableStateFlow<Load>(Load.Idle)
    val stockChat = MutableStateFlow(StockChatState())
    val backendInfo = MutableStateFlow<Load>(Load.Idle)
    val backendConfig = MutableStateFlow<Load>(Load.Idle)
    val messages = MutableSharedFlow<String>(extraBufferCapacity = 8)
    var detailKey: String? = null
        private set

    private fun scoreParams(): Map<String, String?> {
        val w = settings.weights.normalized()
        val t = settings.thresholds.sanitized()
        return mapOf(
            "technical" to fmt(w.technical), "fundamental" to fmt(w.fundamental), "sentiment" to fmt(w.sentiment), "risk" to fmt(w.risk),
            "strong_buy" to fmt(t.strongBuy), "buy" to fmt(t.buy), "hold" to fmt(t.hold),
        )
    }

    private fun fmt(d: Double) = String.format(java.util.Locale.US, "%.2f", d)

    private fun load(target: MutableStateFlow<Load>, block: suspend () -> ApiResult) {
        viewModelScope.launch {
            val previous = target.value
            if (previous !is Load.Ok) target.value = Load.Loading
            try {
                target.value = Load.Ok(block())
            } catch (e: ApiException) {
                if (previous is Load.Ok) { target.value = previous; messages.tryEmit(e.message ?: "Request failed") } else target.value = Load.Err(e.message ?: "Request failed")
            } catch (e: Exception) {
                val msg = e.message ?: "Unexpected error"
                if (previous is Load.Ok) { target.value = previous; messages.tryEmit(msg) } else target.value = Load.Err(msg)
            }
        }
    }

    private fun action(success: String? = null, after: () -> Unit = {}, block: suspend () -> Unit) {
        viewModelScope.launch {
            try {
                block()
                success?.let { messages.tryEmit(it) }
                after()
            } catch (e: Exception) {
                messages.tryEmit(e.message ?: "Request failed")
            }
        }
    }

    fun setMarket(m: String) {
        market.value = m; settings.market = m
        home.value = Load.Idle; discover.value = Load.Idle; lowRisk.value = Load.Idle; screener.value = Load.Idle; watchlist.value = Load.Idle
    }

    fun loadHome() = load(home) { api.get("api/home", mapOf("market" to market.value)) }

    fun loadDiscover() {
        load(discover) { api.get("api/screener", mapOf("market" to market.value, "sort" to "score", "limit" to "8", "min_score" to "1")) }
        load(lowRisk) { api.get("api/screener", mapOf("market" to market.value, "sort" to "risk", "limit" to "5", "risk" to "Low,Medium")) }
        loadScans()
    }

    fun loadExplain() { if (explain.value !is Load.Ok) load(explain) { api.get("api/indicators/explain") } }

    fun loadScans() = load(scans) { api.get("api/scans") }

    fun runScan(universe: String) = action("Scan started. Results appear as stocks finish.", after = { loadScans() }) {
        api.post("api/scans/${universe.uppercase()}/run")
    }

    fun loadScreener() {
        val f = filters.value
        load(screener) {
            api.get(
                "api/screener",
                mapOf(
                    "market" to market.value, "sector" to f.sector, "sort" to f.sort, "limit" to "100",
                    "verdict" to f.verdicts.joinToString(",").ifBlank { null }, "risk" to f.risks.joinToString(",").ifBlank { null },
                    "cap_band" to f.capBands.joinToString(",").ifBlank { null },
                    "min_score" to f.minScore.takeIf { it > 0f }?.let { fmt(it.toDouble()) },
                    "max_price" to f.maxPrice.toDoubleOrNull()?.toString(), "budget" to f.budget.toDoubleOrNull()?.toString(),
                    "min_volume" to f.minVolume.toDoubleOrNull()?.toString(), "min_revenue_growth" to f.minRevenueGrowth.toDoubleOrNull()?.toString(),
                    "horizon" to f.horizon,
                ),
            )
        }
    }

    fun updateFilters(f: ScreenerFilters, reload: Boolean = true) { filters.value = f; if (reload) loadScreener() }

    fun loadQuote(symbol: String, mkt: String) = load(liveQuote) {
        api.yahooQuote(if (mkt.equals("IN", true) && !symbol.endsWith(".NS", true) && !symbol.endsWith(".BO", true)) "${symbol.trim().uppercase()}.NS" else symbol)
    }

    fun loadDetail(symbol: String, mkt: String, force: Boolean = false) {
        val key = "$mkt:$symbol"
        if (!force && key == detailKey && detail.value is Load.Ok) return
        detailKey = key
        detail.value = Load.Idle
        backtest.value = Load.Idle
        sizing.value = Load.Idle
        load(detail) { api.get("api/analysis/${symbol.trim().uppercase()}", mapOf("market" to mkt, "fresh" to if (force) "true" else null) + scoreParams()) }
    }

    fun prepareStockChat(symbol: String, mkt: String) {
        val key = "${mkt.uppercase()}:${symbol.uppercase()}"
        if (stockChat.value.key != key) stockChat.value = StockChatState(key = key)
    }

    fun sendStockChat(symbol: String, mkt: String, text: String, analysis: JsonObject?) {
        val clean = text.trim().take(2400)
        if (clean.isBlank() || stockChat.value.loading) return
        val key = "${mkt.uppercase()}:${symbol.uppercase()}"
        if (stockChat.value.key != key) prepareStockChat(symbol, mkt)
        val next = stockChat.value.messages + StockChatLine("user", clean)
        stockChat.value = stockChat.value.copy(messages = next, loading = true, error = null)
        requestStockChat(symbol, mkt, next, analysis)
    }

    fun retryStockChat(symbol: String, mkt: String, analysis: JsonObject?) {
        val state = stockChat.value
        if (state.loading || state.messages.lastOrNull()?.role != "user") return
        stockChat.value = state.copy(loading = true, error = null)
        requestStockChat(symbol, mkt, state.messages, analysis)
    }

    private fun requestStockChat(symbol: String, mkt: String, history: List<StockChatLine>, analysis: JsonObject?) {
        val expectedKey = "${mkt.uppercase()}:${symbol.uppercase()}"
        viewModelScope.launch {
            try {
                val context = analysis?.deepCopy() ?: JsonObject()
                (liveQuote.value as? Load.Ok)?.obj?.let { quote ->
                    context.add("quote", quote.deepCopy())
                    quote.num("price")?.let { context.addProperty("price", it) }
                }
                val messages = JsonArray().apply {
                    history.takeLast(12).forEach { line ->
                        add(JsonObject().apply {
                            addProperty("role", line.role)
                            addProperty("content", line.content)
                        })
                    }
                }
                val body = JsonObject().apply {
                    addProperty("symbol", symbol.trim().uppercase())
                    addProperty("market", mkt.uppercase())
                    add("messages", messages)
                    add("stock_context", context)
                }
                val response = api.post("api/chat/stock", body).obj
                val reply = response.str("reply")?.trim().orEmpty()
                if (reply.isBlank()) throw ApiException("StockScope AI returned an empty reply. Please retry.")
                if (stockChat.value.key == expectedKey) {
                    stockChat.value = stockChat.value.copy(
                        messages = stockChat.value.messages + StockChatLine("assistant", reply),
                        loading = false,
                        error = null,
                        positionContext = response.obj("position_context"),
                    )
                }
            } catch (e: Exception) {
                if (stockChat.value.key == expectedKey) {
                    val detail = (e as? ApiException)?.message ?: e.message ?: "StockScope AI is unavailable."
                    stockChat.value = stockChat.value.copy(loading = false, error = detail)
                }
            }
        }
    }
    fun clearStockChat(symbol: String, mkt: String) {
        stockChat.value = StockChatState(key = "${mkt.uppercase()}:${symbol.uppercase()}")
    }

    fun runBacktest(symbol: String, mkt: String, horizonDays: Int, threshold: Int) {
        load(backtest) {
            api.get("api/backtest/$symbol", mapOf("market" to mkt, "horizon_days" to horizonDays.toString(), "signal_threshold" to threshold.toString()), useCache = true)
        }
    }

    fun loadWatchlist() = load(watchlist) { api.get("api/watchlist", mapOf("market" to market.value, "quotes" to "true")) }

    fun addToWatchlist(symbol: String, mkt: String) = action("Added ${displaySymbol(symbol.uppercase())} to watchlist", after = { loadWatchlist() }) {
        api.post("api/watchlist", jsonObj("symbol" to symbol.trim().uppercase(), "market" to mkt))
    }

    fun removeFromWatchlist(symbol: String, mkt: String) = action("Removed", after = { loadWatchlist() }) {
        api.delete("api/watchlist/$mkt/$symbol")
    }

    fun loadPortfolio() = load(portfolio) { api.get("api/portfolio") }

    fun addPosition(symbol: String, mkt: String, qty: Double, cost: Double) =
        action("Position added", after = { loadPortfolio() }) {
            api.post("api/portfolio", jsonObj("symbol" to symbol.trim().uppercase(), "market" to mkt, "quantity" to qty, "avg_cost" to cost))
        }

    fun deletePosition(id: Int) = action("Position removed", after = { loadPortfolio() }) { api.delete("api/portfolio/$id") }

    fun positionSize(capital: Double, riskPct: Double, entry: Double, stop: Double, maxPositionPct: Double) {
        load(sizing) {
            api.post("api/portfolio/position-size", jsonObj("capital" to capital, "risk_pct" to riskPct, "entry" to entry, "stop" to stop, "max_position_pct" to maxPositionPct))
        }
    }

    fun loadAlerts() {
        load(alerts) { api.get("api/alerts") }
        load(notifications) { api.get("api/notifications") }
    }

    fun createAlert(symbol: String, mkt: String, kind: String, threshold: Double?, verdict: String?) =
        action("Alert created", after = { loadAlerts() }) {
            api.post("api/alerts", jsonObj("symbol" to symbol.trim().uppercase(), "market" to mkt, "kind" to kind, "threshold" to threshold, "verdict" to verdict))
        }

    fun deleteAlert(id: Int) = action("Alert removed", after = { loadAlerts() }) { api.delete("api/alerts/$id") }

    fun checkAlertsNow() = action(null, after = { loadAlerts() }) {
        val r = api.post("api/alerts/check").obj
        val n = r.objs("triggered").size
        messages.tryEmit(if (n == 0) "No alerts triggered right now." else "$n alert(s) triggered. See notifications.")
    }

    fun testConnection() {
        load(backendInfo) { api.get("api/health", useCache = false) }
        load(backendConfig) { api.get("api/config", useCache = false) }
    }

    fun saveConnection(url: String, key: String) {
        settings.baseUrl = url
        settings.apiKey = key
        listOf(home, discover, lowRisk, screener, watchlist, portfolio, alerts, notifications, scans, detail, liveQuote).forEach { it.value = Load.Idle }
        testConnection()
    }

    fun saveScoring(w: Weights, t: Thresholds) {
        settings.weights = w.normalized(); settings.thresholds = t.sanitized()
        detail.value = Load.Idle; detailKey = null
        messages.tryEmit("Scoring preferences saved. New analyses use them.")
    }

    fun setBackgroundAlerts(on: Boolean) {
        settings.backgroundAlerts = on
        AlertScheduler.apply(getApplication(), on)
    }
}
