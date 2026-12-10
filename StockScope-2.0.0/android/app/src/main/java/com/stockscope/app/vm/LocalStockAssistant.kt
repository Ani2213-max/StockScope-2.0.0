package com.stockscope.app.vm

import com.google.gson.JsonElement
import com.google.gson.JsonObject
import java.util.Locale

/**
 * Free on-device StockScope research assistant. It synthesizes loaded evidence using transparent rules and templates;
 * it is not a hosted generative model and never invents prices, targets, or probabilities.
 */
internal object LocalStockAssistant {
    fun answer(question: String, symbol: String, market: String, data: JsonObject?): String {
        val q = question.lowercase(Locale.ROOT)
        val stock = symbol.uppercase(Locale.ROOT)
        val region = if (market.equals("CA", true)) "Canada" else "United States"
        if (data == null || data.entrySet().isEmpty()) {
            return "StockScope AI can run on this phone for free, without a subscription or AI API key. " +
                "I don't have a completed $stock analysis loaded yet. Open its research page and refresh the data, then ask again.\n\n" +
                "I can only explain information already loaded in StockScope; I cannot invent a current quote or financial result."
        }

        val score = display(data.get("score"))
        val verdict = display(data.get("verdict"))
        val risk = display(data.get("risk_level"))
        val quote = data.getAsJsonObject("quote")
        val price = display(data.get("price") ?: quote?.get("price"))
        val currency = display(data.get("currency") ?: quote?.get("currency"))
        val delayLabel = display(quote?.get("delay_label"))
        val quoteTime = display(quote?.get("as_of_utc"))
        val summary = display(data.get("summary"))
        val bull = display(data.get("bull_case"))
        val bear = display(data.get("bear_case"))
        val risks = display(data.get("key_risks"))
        val fundamentals = display(data.get("fundamental_reasons") ?: data.get("fundamentals"))
        val technicals = display(data.get("indicators") ?: data.get("dimensions"))
        val sentiment = display(data.get("sentiment"))
        val missing = display(data.get("unavailable_components"))
        val position = positionSummary(data.getAsJsonObject("saved_portfolio_position"))

        val intro = buildString {
            append("$stock ($region) — ")
            append(if (verdict != "Not available") verdict else "StockScope research")
            if (score != "Not available") append(" | Score: $score/100")
            if (risk != "Not available") append(" | Risk: $risk")
            if (price != "Not available") append(" | Price: $price $currency")
            append(".")
        }

        val response = when {
            listOf("my position", "my holding", "my shares", "average entry", "profit", "loss", "p&l").any { q.contains(it) } ->
                section("Your saved position", position) +
                    section("Current assessment", summary) + section("Main risks", risks) +
                    "\nA saved position's unrealized return is based on the loaded quote and recorded average cost. It excludes fees, taxes, FX conversion and any shares not recorded in this app."

            listOf("risk", "downside", "danger", "volatile", "what could go wrong").any { q.contains(it) } ->
                section("Main risks", risks) + section("Bear case", bear) +
                    section("Data limitations", missing) + section("Your saved position", position)

            listOf("buy", "add", "wait", "sell", "hold", "should i", "worth").any { q.contains(it) } ->
                "Evidence to consider:\n" + section("Current assessment", summary) +
                    section("Bull case", bull) + section("Bear case", bear) +
                    section("Key risks", risks) + section("Your saved position", position) +
                    "\nA Buy/Hold/Avoid label is a screening signal, not a prediction. Compare the current price with your time horizon, diversification, and ability to tolerate losses. This score alone cannot determine a suitable trade."

            listOf("target", "forecast", "predict", "next week", "tomorrow", "price by", "how high").any { q.contains(it) } ->
                section("What the loaded evidence says", summary) +
                    section("Technical evidence", technicals) +
                    section("Bull case", bull) + section("Bear case", bear) +
                    "\nStockScope does not calculate a dependable future price target from this data. A precise target or next-week prediction would be speculative; use the scenarios and levels shown in the research page instead."

            listOf("score", "verdict", "rating", "why").any { q.contains(it) } ->
                section("Summary", summary) + section("Fundamental evidence", fundamentals) +
                    section("Technical indicators", technicals) + section("News and sentiment", sentiment) +
                    section("Unavailable data", missing)

            listOf("fundamental", "revenue", "profit", "earnings", "valuation", "debt", "dividend", "cash flow", "pe ratio").any { q.contains(it) } ->
                section("Fundamental evidence", fundamentals) + section("Summary", summary) +
                    section("Data limitations", missing)

            listOf("technical", "chart", "indicator", "momentum", "rsi", "moving average", "macd", "cross", "support", "resistance", "breakout").any { q.contains(it) } ->
                section("Technical evidence", technicals) +
                    section("Cross interpretation", macdCrossRead(data)) +
                    section("Summary", summary) +
                    "\nTechnical signals are lagging clues, not probability forecasts. Look for agreement from price trend, volume, momentum and risk controls; review the backtest for its sample size and limitations."

            listOf("news", "sentiment", "headline", "what happened").any { q.contains(it) } ->
                section("News and sentiment", sentiment) + section("Summary", summary) +
                    "\nHeadlines can be incomplete or misclassified. Open the listed source articles before relying on a news signal."

            else ->
                section("Current assessment", summary) + section("Bull case", bull) +
                    section("Bear case", bear) + section("Key risks", risks) +
                    section("Fundamental evidence", fundamentals) +
                    section("Technical evidence", technicals) +
                    section("News and sentiment", sentiment) +
                    section("Your saved position", position) +
                    section("Unavailable data", missing)
        }

        return intro + "\n\n" + response.trim() +
            "\n\nQuote status: $delayLabel." +
            (if (quoteTime != "Not available") " Quote timestamp: $quoteTime." else "") +
            "\n\nAI mode: free on-device evidence assistant. It uses the StockScope data already loaded on your phone; no API key or subscription is required. Optional cloud Gemini chat is separate and only works when configured by the server owner. This assistant is not ChatGPT or a financial adviser; verify important figures before acting."
    }

    private fun positionSummary(position: JsonObject?): String {
        if (position == null || position.entrySet().isEmpty()) return "No saved holding for this ticker was found."
        val quantity = display(position.get("quantity"))
        val average = display(position.get("average_entry_price"))
        val currency = display(position.get("currency"))
        val current = display(position.get("current_price"))
        val marketValue = display(position.get("market_value"))
        val pl = display(position.get("unrealized_pl"))
        val plPct = display(position.get("unrealized_pl_pct"))
        return "$quantity shares | average entry $average $currency | current price $current $currency | " +
            "market value $marketValue $currency | unrealized P/L $pl $currency ($plPct%). " +
            "This uses the saved average cost and latest loaded quote."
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
        else "$label:\n$value\n"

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
            }.joinToString("\n") { "• $it" }.ifBlank { "Not available" }
            value.isJsonObject -> value.asJsonObject.entrySet().joinToString("\n") { (key, item) ->
                key.replace('_', ' ') + ": " + display(item)
            }
            else -> value.toString()
        }
    }
}
