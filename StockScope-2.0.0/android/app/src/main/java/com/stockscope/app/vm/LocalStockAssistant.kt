package com.stockscope.app.vm

import com.google.gson.JsonElement
import com.google.gson.JsonObject
import java.util.Locale

/** Free, deterministic, on-device evidence summarisation; not a hosted generative LLM. */
internal object LocalStockAssistant {
    fun answer(question: String, symbol: String, market: String, data: JsonObject?): String {
        val q = question.lowercase(Locale.ROOT)
        val stock = symbol.uppercase(Locale.ROOT)
        val region = if (market.equals("IN", true)) "India" else "US"
        if (data == null || data.entrySet().isEmpty()) {
            return "I can answer without a subscription or API key, but I don't have a current " + stock +
                " analysis loaded yet. Open the stock's Analysis page and refresh its data, then ask again.\n\n" +
                "This offline assistant explains evidence already available in StockScope; it does not fetch live prices itself."
        }

        val score = display(data.get("score"))
        val verdict = display(data.get("verdict"))
        val risk = display(data.get("risk_level"))
        val quote = data.getAsJsonObject("quote")
        val price = display(data.get("price") ?: quote?.get("price"))
        val delayLabel = display(quote?.get("delay_label"))
        val quoteTime = display(quote?.get("as_of_utc"))
        val summary = display(data.get("summary"))
        val bull = display(data.get("bull_case"))
        val bear = display(data.get("bear_case"))
        val risks = display(data.get("key_risks"))
        val fundamentals = display(data.get("fundamental_reasons") ?: data.get("fundamentals"))
        val technicals = display(data.get("indicators") ?: data.get("dimensions"))
        val missing = display(data.get("unavailable_components"))

        val intro = buildString {
            append(stock + " (" + region + ") — ")
            append(if (verdict != "Not available") verdict else "StockScope analysis")
            if (score != "Not available") append(" | Score: " + score + "/100")
            if (risk != "Not available") append(" | Risk: " + risk)
            if (price != "Not available") append(" | Price: " + price)
            append(".")
        }

        val response = when {
            listOf("risk", "downside", "danger", "loss", "volatile").any { q.contains(it) } ->
                section("Main risks", risks) + section("Bear case", bear) + section("Data limitations", missing)
            listOf("buy", "add", "wait", "sell", "hold", "should i", "worth").any { q.contains(it) } ->
                "Evidence to consider:\n" + section("Bull case", bull) + section("Bear case", bear) +
                    section("Key risks", risks) +
                    "\nA Buy/Hold/Avoid label is a screening signal, not a prediction. Compare the current price with your time horizon, diversification, and ability to tolerate losses. This score alone cannot determine a suitable trade."
            listOf("score", "verdict", "rating", "why").any { q.contains(it) } ->
                section("Summary", summary) + section("Fundamental evidence", fundamentals) +
                    section("Technical indicators", technicals) + section("Unavailable data", missing)
            listOf("fundamental", "revenue", "profit", "earnings", "valuation", "debt").any { q.contains(it) } ->
                section("Fundamental evidence", fundamentals) + section("Summary", summary) + section("Missing components", missing)
            listOf("technical", "chart", "indicator", "momentum", "rsi", "moving average", "macd", "cross").any { q.contains(it) } ->
                section("Technical evidence", technicals) +
                    section("Cross interpretation", macdCrossRead(data)) +
                    section("Summary", summary) +
                    "\nCrosses are lagging clues, not probability forecasts. Look for agreement from price trend, volume and ADX; review the backtest for historical results and its sample size."
            else ->
                section("Current assessment", summary) + section("Bull case", bull) +
                    section("Bear case", bear) + section("Key risks", risks) +
                    section("Fundamental evidence", fundamentals)
        }

        return intro + "\n\n" + response.trim() +
            "\n\nQuote status: " + delayLabel + "." +
            (if (quoteTime != "Not available") " Quote timestamp: " + quoteTime + "." else "") +
            "\n\nOffline mode: this answer is generated on your phone from the latest quote and StockScope analysis loaded in the app. It is not ChatGPT or a cloud AI model. Verify important figures before acting."
    }

    private fun macdCrossRead(data: JsonObject): String {
        val ind = data.getAsJsonObject("indicators") ?: return "Indicator data is unavailable."
        val histogram = ind.get("macd_hist")?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asDouble
        return when {
            display(ind.get("macd_cross_up")) == "true" ->
                "MACD crossed above its signal line recently: a bullish momentum clue, stronger when MACD is above zero and price is above its 50-day average."
            display(ind.get("macd_cross_down")) == "true" ->
                "MACD crossed below its signal line recently: a bearish momentum clue, stronger when MACD is below zero and price is below its 50-day average."
            histogram != null && histogram > 0 ->
                "MACD is currently above its signal line, but no recent crossover is flagged."
            histogram != null ->
                "MACD is currently below its signal line, but no recent crossover is flagged."
            else -> "MACD crossover data is unavailable."
        }
    }

    private fun section(label: String, value: String): String =
        if (value == "Not available" || value.isBlank() || value == "[]" || value == "{}") ""
        else label + ":\n" + value + "\n"

    private fun display(value: JsonElement?): String {
        if (value == null || value.isJsonNull) return "Not available"
        return when {
            value.isJsonPrimitive -> value.asJsonPrimitive.let {
                when {
                    it.isString -> it.asString
                    it.isNumber -> it.asNumber.toString()
                    it.isBoolean -> it.asBoolean.toString()
                    else -> it.toString()
                }
            }
            value.isJsonArray -> value.asJsonArray.mapNotNull { item ->
                val text = display(item)
                text.takeIf { it != "Not available" && it.isNotBlank() }
            }.joinToString("\n") { "• " + it }.ifBlank { "Not available" }
            value.isJsonObject -> value.asJsonObject.entrySet().joinToString("\n") { (key, item) ->
                key.replace('_', ' ') + ": " + display(item)
            }
            else -> value.toString()
        }
    }
}