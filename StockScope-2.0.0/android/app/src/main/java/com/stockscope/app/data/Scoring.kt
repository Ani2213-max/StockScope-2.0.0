package com.stockscope.app.data

/** User-adjustable score weights. Always normalised so the four components sum to 100%. */
data class Weights(val technical: Double = 30.0, val fundamental: Double = 35.0, val sentiment: Double = 15.0, val risk: Double = 20.0) {
    fun normalized(): Weights {
        val clean = listOf(technical, fundamental, sentiment, risk).map { it.coerceAtLeast(0.0) }
        val total = clean.sum()
        if (total <= 0.0) return Weights()
        return Weights(clean[0] / total * 100, clean[1] / total * 100, clean[2] / total * 100, clean[3] / total * 100)
    }
}

/** Verdict thresholds; must satisfy 0 < hold < buy < strongBuy <= 100. */
data class Thresholds(val strongBuy: Double = 85.0, val buy: Double = 70.0, val hold: Double = 45.0) {
    fun sanitized(): Thresholds {
        val h = hold.coerceIn(1.0, 97.0)
        val b = buy.coerceIn(h + 1, 98.0)
        val s = strongBuy.coerceIn(b + 1, 100.0)
        return Thresholds(s, b, h)
    }

    fun verdictFor(score: Double): String = when {
        score >= strongBuy -> "Strong Buy"
        score >= buy -> "Buy"
        score >= hold -> "Hold"
        else -> "Avoid"
    }
}
