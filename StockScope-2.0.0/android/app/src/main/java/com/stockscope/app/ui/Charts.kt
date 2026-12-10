package com.stockscope.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.google.gson.JsonObject
import com.stockscope.app.data.num
import com.stockscope.app.data.str
import com.stockscope.app.ui.theme.SC
import kotlin.math.max
import kotlin.math.min

data class Bar(
    val date: String, val open: Double?, val high: Double?, val low: Double?, val close: Double?, val volume: Double?,
    val sma20: Double?, val sma50: Double?, val sma200: Double?, val ema20: Double?,
    val bbUpper: Double?, val bbLower: Double?, val rsi: Double?, val macd: Double?, val macdSignal: Double?,
)

fun parseBars(rows: List<JsonObject>): List<Bar> = rows.mapNotNull { r ->
    val c = r.num("close") ?: return@mapNotNull null
    Bar(
        r.str("date") ?: "", r.num("open") ?: c, r.num("high") ?: c, r.num("low") ?: c, c, r.num("volume"),
        r.num("sma20"), r.num("sma50"), r.num("sma200"), r.num("ema20"),
        r.num("bbUpper"), r.num("bbLower"), r.num("rsi"), r.num("macd"), r.num("macdSignal"),
    )
}

enum class ChartMode { Line, Candles }

private val gridColor = Color(0xFF1E2B4D)

private fun Modifier.selectIndex(count: Int, onSelect: (Int) -> Unit): Modifier =
    this.pointerInput(count) {
        detectTapGestures { o -> onSelect(((o.x / size.width) * count).toInt().coerceIn(0, max(0, count - 1))) }
    }.pointerInput(count) {
        detectDragGestures { change, _ ->
            change.consume()
            onSelect(((change.position.x / size.width) * count).toInt().coerceIn(0, max(0, count - 1)))
        }
    }

private fun DrawScope.line(values: List<Double?>, lo: Double, hi: Double, color: Color, width: Float = 3f, w: Float = size.width, h: Float = size.height) {
    if (values.isEmpty()) return
    val path = Path()
    var started = false
    val step = w / values.size
    values.forEachIndexed { i, v ->
        if (v == null) { started = false; return@forEachIndexed }
        val x = step * i + step / 2
        val y = h - ((v - lo) / (hi - lo)).toFloat() * h
        if (!started) { path.moveTo(x, y); started = true } else path.lineTo(x, y)
    }
    drawPath(path, color, style = Stroke(width = width))
}

@Composable
fun PriceChart(
    bars: List<Bar>, mode: ChartMode, showSma: Boolean, showBands: Boolean,
    selected: Int?, onSelect: (Int) -> Unit, modifier: Modifier = Modifier,
) {
    if (bars.size < 2) return
    val measurer = rememberTextMeasurer()
    val labelStyle = remember { TextStyle(color = SC.Muted, fontSize = 9.sp) }
    // Range and overlay series depend only on the data and options, not pointer position.
    val rawRange = remember(bars, showBands) {
        var lo = Double.MAX_VALUE
        var hi = -Double.MAX_VALUE
        bars.forEach { b ->
            lo = min(lo, min(b.low ?: b.close!!, b.close!!))
            hi = max(hi, max(b.high ?: b.close, b.close))
            if (showBands) {
                b.bbLower?.let { lo = min(lo, it) }
                b.bbUpper?.let { hi = max(hi, it) }
            }
        }
        lo to hi
    }
    val sma20 = remember(bars) { bars.map { it.sma20 } }
    val sma50 = remember(bars) { bars.map { it.sma50 } }
    val sma200 = remember(bars) { bars.map { it.sma200 } }
    val bbUpper = remember(bars) { bars.map { it.bbUpper } }
    val bbLower = remember(bars) { bars.map { it.bbLower } }
    Canvas(modifier.fillMaxWidth().height(220.dp).selectIndex(bars.size, onSelect)) {
        val padRight = 46.dp.toPx()
        val plotW = size.width - padRight
        var lo = rawRange.first
        var hi = rawRange.second
        if (hi <= lo) { hi = lo + 1 }
        val pad = (hi - lo) * 0.05; lo -= pad; hi += pad
        fun y(v: Double) = size.height - ((v - lo) / (hi - lo)).toFloat() * size.height
        for (i in 0..4) {
            val v = lo + (hi - lo) * i / 4
            val yy = y(v)
            drawLine(gridColor, Offset(0f, yy), Offset(plotW, yy), 1f)
            drawText(measurer, String.format("%.2f", v), Offset(plotW + 4.dp.toPx(), yy - 6.dp.toPx()), labelStyle)
        }
        val step = plotW / bars.size
        val up = bars.last().close!! >= bars.first().close!!
        val lineColor = if (up) SC.Green else SC.Red
        if (mode == ChartMode.Line) {
            val path = Path(); val fill = Path()
            bars.forEachIndexed { i, b ->
                val x = step * i + step / 2; val yy = y(b.close!!)
                if (i == 0) { path.moveTo(x, yy); fill.moveTo(x, size.height); fill.lineTo(x, yy) } else { path.lineTo(x, yy); fill.lineTo(x, yy) }
            }
            fill.lineTo(step * (bars.size - 1) + step / 2, size.height); fill.close()
            drawPath(fill, lineColor.copy(alpha = 0.10f))
            drawPath(path, lineColor, style = Stroke(width = 3f))
        } else {
            bars.forEachIndexed { i, b ->
                val x = step * i + step / 2
                val col = if (b.close!! >= (b.open ?: b.close)) SC.Green else SC.Red
                drawLine(col, Offset(x, y(b.high ?: b.close)), Offset(x, y(b.low ?: b.close)), 1.5f)
                val top = y(max(b.open ?: b.close, b.close)); val bottom = y(min(b.open ?: b.close, b.close))
                val bw = max(1.5f, step * 0.7f)
                drawRect(col, Offset(x - bw / 2, top), Size(bw, max(1.5f, bottom - top)))
            }
        }
        // indicator overlays are drawn inside the plot width only
        val plot = { vals: List<Double?>, c: Color -> line(vals, lo, hi, c, 2f, plotW, size.height) }
        if (showSma) {
            plot(sma20, SC.Amber); plot(sma50, SC.Blue); plot(sma200, SC.Purple)
        }
        if (showBands) {
            plot(bbUpper, SC.Neutral.copy(alpha = 0.7f)); plot(bbLower, SC.Neutral.copy(alpha = 0.7f))
        }
        selected?.let { i ->
            val x = step * i + step / 2
            drawLine(SC.Text.copy(alpha = 0.5f), Offset(x, 0f), Offset(x, size.height), 1.5f)
        }
    }
}

@Composable
fun VolumeChart(bars: List<Bar>, selected: Int?, onSelect: (Int) -> Unit, modifier: Modifier = Modifier) {
    if (bars.size < 2) return
    Canvas(modifier.fillMaxWidth().height(56.dp).selectIndex(bars.size, onSelect)) {
        val plotW = size.width - 46.dp.toPx()
        val maxV = bars.maxOf { it.volume ?: 0.0 }.takeIf { it > 0 } ?: return@Canvas
        val step = plotW / bars.size
        bars.forEachIndexed { i, b ->
            val v = b.volume ?: return@forEachIndexed
            val h = (v / maxV).toFloat() * size.height
            val col = if (b.close!! >= (b.open ?: b.close)) SC.Green else SC.Red
            drawRect(col.copy(alpha = if (i == selected) 1f else 0.55f), Offset(step * i + step * 0.15f, size.height - h), Size(max(1f, step * 0.7f), h))
        }
    }
}

@Composable
fun RsiChart(bars: List<Bar>, selected: Int?, onSelect: (Int) -> Unit, modifier: Modifier = Modifier) {
    if (bars.size < 2) return
    val measurer = rememberTextMeasurer()
    Canvas(modifier.fillMaxWidth().height(80.dp).selectIndex(bars.size, onSelect)) {
        val plotW = size.width - 46.dp.toPx()
        fun y(v: Double) = size.height - (v / 100.0).toFloat() * size.height
        drawRect(SC.Red.copy(alpha = 0.06f), Offset(0f, y(100.0)), Size(plotW, y(70.0) - y(100.0)))
        drawRect(SC.Green.copy(alpha = 0.06f), Offset(0f, y(30.0)), Size(plotW, y(0.0) - y(30.0)))
        listOf(30.0, 70.0).forEach { drawLine(gridColor, Offset(0f, y(it)), Offset(plotW, y(it)), 1f) }
        listOf(30, 70).forEach { drawText(measurer, "$it", Offset(plotW + 4.dp.toPx(), y(it.toDouble()) - 6.dp.toPx()), TextStyle(color = SC.Muted, fontSize = 9.sp)) }
        line(bars.map { it.rsi }, 0.0, 100.0, SC.Purple, 2.5f, plotW, size.height)
        selected?.let { i -> val x = plotW / bars.size * i + plotW / bars.size / 2; drawLine(SC.Text.copy(alpha = 0.4f), Offset(x, 0f), Offset(x, size.height), 1.5f) }
    }
}

@Composable
fun MacdChart(bars: List<Bar>, selected: Int?, onSelect: (Int) -> Unit, modifier: Modifier = Modifier) {
    if (bars.size < 2) return
    Canvas(modifier.fillMaxWidth().height(80.dp).selectIndex(bars.size, onSelect)) {
        val plotW = size.width - 46.dp.toPx()
        val vals = bars.flatMap { listOfNotNull(it.macd, it.macdSignal, if (it.macd != null && it.macdSignal != null) it.macd - it.macdSignal else null) }
        if (vals.isEmpty()) return@Canvas
        val m = vals.maxOf { kotlin.math.abs(it) }.takeIf { it > 0 } ?: 1.0
        val lo = -m * 1.1; val hi = m * 1.1
        fun y(v: Double) = size.height - ((v - lo) / (hi - lo)).toFloat() * size.height
        drawLine(gridColor, Offset(0f, y(0.0)), Offset(plotW, y(0.0)), 1f)
        val step = plotW / bars.size
        bars.forEachIndexed { i, b ->
            if (b.macd != null && b.macdSignal != null) {
                val h = b.macd - b.macdSignal
                drawRect((if (h >= 0) SC.Green else SC.Red).copy(alpha = 0.5f), Offset(step * i + step * 0.15f, min(y(h), y(0.0))), Size(max(1f, step * 0.7f), kotlin.math.abs(y(h) - y(0.0))))
            }
        }
        val region = { v: List<Double?>, c: Color -> line(v, lo, hi, c, 2f, plotW, size.height) }
        region(bars.map { it.macd }, SC.Blue); region(bars.map { it.macdSignal }, SC.Amber)
        selected?.let { i -> val x = step * i + step / 2; drawLine(SC.Text.copy(alpha = 0.4f), Offset(x, 0f), Offset(x, size.height), 1.5f) }
    }
}

/** Horizontal stacked allocation bar for portfolio / sector weights. */
@Composable
fun AllocationBar(parts: List<Pair<String, Double>>, modifier: Modifier = Modifier) {
    val colors = listOf(SC.Blue, SC.Green, SC.Amber, SC.Purple, SC.Red, Color(0xFF14B8A6), Color(0xFFEC4899), SC.Neutral)
    Canvas(modifier.fillMaxWidth().height(14.dp)) {
        val total = parts.sumOf { it.second }.takeIf { it > 0 } ?: return@Canvas
        var x = 0f
        parts.forEachIndexed { i, p ->
            val w = (p.second / total).toFloat() * size.width
            drawRect(colors[i % colors.size], Offset(x, 0f), Size(max(0f, w - 2f), size.height))
            x += w
        }
    }
}

fun allocationColor(i: Int): Color = listOf(SC.Blue, SC.Green, SC.Amber, SC.Purple, SC.Red, Color(0xFF14B8A6), Color(0xFFEC4899), SC.Neutral)[i % 8]
