package com.stockscope.app.data

import java.time.Duration
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.abs

const val UNAVAILABLE = "Unavailable"

const val DISCLAIMER =
    "StockScope provides educational market research and analytical signals. It does not provide guaranteed predictions or " +
        "personalized financial advice. Market data may be delayed or incomplete. Investing involves risk, including possible loss of principal."

fun currencySymbol(code: String?): String = when (code) {
    "CAD" -> "C$"
    "USD", null -> "$"
    "EUR" -> "€"
    "GBP" -> "£"
    else -> "$code "
}

fun fmtPrice(v: Double?, currency: String? = "USD"): String =
    if (v == null) UNAVAILABLE else currencySymbol(currency) + String.format(Locale.US, if (abs(v) >= 1000) "%,.2f" else "%.2f", v)

fun fmtNum(v: Double?, digits: Int = 2): String =
    if (v == null) UNAVAILABLE else String.format(Locale.US, "%,.${digits}f", v)

fun fmtPct(v: Double?, digits: Int = 2, signed: Boolean = true): String =
    if (v == null) UNAVAILABLE else String.format(Locale.US, if (signed) "%+.${digits}f%%" else "%.${digits}f%%", v)

/** Ratio such as 0.25 -> "25.0%". */
fun fmtRatioPct(v: Double?, digits: Int = 1): String = if (v == null) UNAVAILABLE else fmtPct(v * 100, digits, signed = false)

fun fmtCompact(v: Double?, currency: String? = null): String {
    if (v == null) return UNAVAILABLE
    val a = abs(v)
    val prefix = if (currency != null) currencySymbol(currency) else ""
    val (div, suffix) = when {
        a >= 1e12 -> 1e12 to "T"
        a >= 1e9 -> 1e9 to "B"
        a >= 1e6 -> 1e6 to "M"
        a >= 1e3 -> 1e3 to "K"
        else -> 1.0 to ""
    }
    return prefix + String.format(Locale.US, if (div == 1.0) "%.0f" else "%.2f", v / div) + suffix
}

/** Display ticker without Yahoo's default TSX suffix; preserve alternate Canadian exchange suffixes. */
fun displaySymbol(symbol: String): String = symbol.removeSuffix(".TO")

/** Convert user-entered Canadian tickers to Yahoo Finance provider symbols. */
fun providerSymbol(symbol: String, market: String): String {
    val value = symbol.trim().uppercase(Locale.ROOT).replace(" ", "")
    if (market.uppercase(Locale.ROOT) != "CA" || value.startsWith("^") || value.contains("=") ||
        value.endsWith(".TO") || value.endsWith(".V") || value.endsWith(".CN") || value.endsWith(".NE")) {
        return value
    }
    val base = if (value.endsWith(".B")) value.dropLast(2) + "-B" else value.replace(".", "-")
    return "$base.TO"
}

fun sanitizeMarket(market: String?): String = if (market.equals("CA", ignoreCase = true)) "CA" else "US"
fun marketLabel(market: String): String = if (sanitizeMarket(market) == "CA") "Canada" else "United States"

private val shortFmt = DateTimeFormatter.ofPattern("d MMM, HH:mm", Locale.US).withZone(ZoneId.systemDefault())

fun fmtTimestamp(iso: String?): String {
    if (iso.isNullOrBlank()) return UNAVAILABLE
    return try {
        shortFmt.format(Instant.parse(iso.replace("+00:00", "Z")))
    } catch (e: Exception) {
        iso
    }
}

fun fmtEpoch(seconds: Double?): String =
    if (seconds == null) "never" else shortFmt.format(Instant.ofEpochSecond(seconds.toLong()))

fun ageText(iso: String?, now: Instant = Instant.now()): String {
    if (iso.isNullOrBlank()) return UNAVAILABLE
    return try {
        val mins = Duration.between(Instant.parse(iso.replace("+00:00", "Z")), now).toMinutes()
        when {
            mins < 1 -> "just now"
            mins < 60 -> "${mins}m ago"
            mins < 48 * 60 -> "${mins / 60}h ago"
            else -> "${mins / 1440}d ago"
        }
    } catch (e: Exception) {
        UNAVAILABLE
    }
}

/** Human label for the backend's data_status. Delayed or stale data is never presented as live. */
fun dataStatusLabel(status: String?): String = when (status) {
    "delayed" -> "Delayed"
    "stale" -> "Stale"
    "last_close" -> "Last close"
    "realtime", "real-time" -> "Real-time"
    else -> "Status unknown"
}
