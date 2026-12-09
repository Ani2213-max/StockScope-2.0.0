package com.stockscope.app.data

import com.google.gson.JsonElement
import com.google.gson.JsonObject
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
