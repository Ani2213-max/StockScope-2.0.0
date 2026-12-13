package com.stockscope.app.data

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import com.stockscope.app.BuildConfig
import java.util.UUID

/**
 * Backend URL, API key and preferences. The API key lives in EncryptedSharedPreferences (Android Keystore backed) and is
 * entered by the user at runtime; it is never compiled into the APK.
 */
class SettingsStore(context: Context) : ConnectionConfig {
    private val plain: SharedPreferences = context.getSharedPreferences("stockscope_prefs", Context.MODE_PRIVATE)
    private val secure: SharedPreferences? = try {
        val key = MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build()
        EncryptedSharedPreferences.create(
            context, "stockscope_secure", key,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
        )
    } catch (e: Exception) {
        null  // Keystore unavailable (rare): keep the key in memory only rather than writing it in plain text.
    }
    private var memoryKey: String? = null

    override var baseUrl: String
        get() {
            val saved = plain.getString("base_url", null)?.takeIf { it.isNotBlank() }
                ?: return BuildConfig.DEFAULT_API_URL
            val normalized = ApiClient.normalizeBase(saved)
            // Migrate installs that saved the retired API hostname before the Canada backend was deployed.
            if (normalized.contains("stockscope-api.onrender.com", ignoreCase = true)) {
                plain.edit().putString("base_url", BuildConfig.DEFAULT_API_URL).apply()
                return BuildConfig.DEFAULT_API_URL
            }
            return normalized
        }
        set(v) = plain.edit().putString("base_url", ApiClient.normalizeBase(v)).apply()

    override var apiKey: String
        get() = memoryKey ?: secure?.getString("api_key", "").orEmpty()
        set(v) {
            memoryKey = v.trim()
            secure?.edit()?.putString("api_key", v.trim())?.apply()
        }

    override val deviceId: String
        get() {
            val existing = plain.getString("device_id", null)
            if (existing != null) return existing
            val id = "sd-" + UUID.randomUUID().toString().replace("-", "").take(24)
            plain.edit().putString("device_id", id).apply()
            return id
        }

    var market: String
        get() = plain.getString("market", "US") ?: "US"
        set(v) = plain.edit().putString("market", v).apply()

    var weights: Weights
        get() = Weights(
            plain.getFloat("w_tech", 30f).toDouble(), plain.getFloat("w_fund", 35f).toDouble(),
            plain.getFloat("w_sent", 15f).toDouble(), plain.getFloat("w_risk", 20f).toDouble(),
        )
        set(w) = plain.edit().putFloat("w_tech", w.technical.toFloat()).putFloat("w_fund", w.fundamental.toFloat())
            .putFloat("w_sent", w.sentiment.toFloat()).putFloat("w_risk", w.risk.toFloat()).apply()

    var thresholds: Thresholds
        get() = Thresholds(plain.getFloat("t_sb", 85f).toDouble(), plain.getFloat("t_buy", 70f).toDouble(), plain.getFloat("t_hold", 45f).toDouble())
        set(t) = plain.edit().putFloat("t_sb", t.strongBuy.toFloat()).putFloat("t_buy", t.buy.toFloat()).putFloat("t_hold", t.hold.toFloat()).apply()

    var backgroundAlerts: Boolean
        get() = plain.getBoolean("bg_alerts", true)
        set(v) = plain.edit().putBoolean("bg_alerts", v).apply()
}
