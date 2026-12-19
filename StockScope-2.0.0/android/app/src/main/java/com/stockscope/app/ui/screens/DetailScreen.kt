package com.stockscope.app.ui.screens

import android.content.Intent
import android.net.Uri
import android.webkit.WebView
import android.webkit.WebSettings
import android.webkit.WebViewClient
import android.graphics.Bitmap
import android.view.View
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material.icons.filled.ChevronRight
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.google.gson.JsonObject
import com.stockscope.app.data.*
import com.stockscope.app.ui.*
import com.stockscope.app.ui.theme.SC
import com.stockscope.app.vm.AppViewModel
import com.stockscope.app.vm.Load

@Composable
fun DetailScreen(vm: AppViewModel, symbol: String, market: String, onBack: () -> Unit, onOpenChat: () -> Unit) {
    val state by vm.detail.collectAsState()
    val quoteState by vm.liveQuote.collectAsState()
    LaunchedEffect(symbol, market) {
        vm.loadDetail(symbol, market); vm.loadQuote(symbol, market); vm.loadExplain()
        while (true) {
            val current = (vm.liveQuote.value as? Load.Ok)?.obj
            val session = current?.str("market_session")?.uppercase()
            val refreshMs = if (session == "REGULAR" || session == "PRE" || session == "POST") 5_000L else 30_000L
            kotlinx.coroutines.delay(refreshMs)
            vm.loadQuote(symbol, market)
        }
    }
    var showAdd by remember { mutableStateOf(false) }
    if (showAdd) AddPositionDialog(initialSymbol = symbol, initialMarket = market, onDismiss = { showAdd = false }) { s, m, q, c -> vm.addPosition(s, m, q, c); showAdd = false }
    Page(displaySymbol(symbol), vm, onRefresh = { vm.loadDetail(symbol, market, force = true); vm.loadQuote(symbol, market) }, actions = {
        TextButton(onClick = onBack) { Text("Back") }
    }) {
        LoadView(state, { vm.loadDetail(symbol, market, force = true) }) { a ->
            Header(a, (quoteState as? Load.Ok)?.obj)
            AiEntryCard(symbol, onOpenChat)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { vm.addToWatchlist(symbol, market) }, Modifier.weight(1f), contentPadding = PaddingValues(horizontal = 8.dp)) { Text("Watch", maxLines = 1) }
                OutlinedButton(onClick = { showAdd = true }, Modifier.weight(1f), contentPadding = PaddingValues(horizontal = 8.dp)) { Text("Add to portfolio", maxLines = 1) }
            }
            VerdictSection(a)
            ChartsSection(a, symbol, market)
            TradePlanSection(a, vm)
            ScenarioSection(a)
            IndicatorSection(a, vm, symbol, market)
            FundamentalSection(a)
            PeerSection(a)
            SentimentSection(a)
            SmartMoneySection(a)
            MarketSection(a)
            EvidenceSection(a)
            BacktestSection(a, vm, symbol, market)
            SourcesSection(a)
        }
        Disclaimer()
    }
}

@Composable
private fun AiEntryCard(symbol: String, onOpenChat: () -> Unit) {
    ScCard(onClick = onOpenChat) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Icon(Icons.Default.AutoAwesome, null, tint = SC.Blue, modifier = Modifier.size(23.dp))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text("Ask AI about $symbol", style = MaterialTheme.typography.titleSmall)
                Text("Review your holding, ask about risks, or explore scenarios using this stock's analysis.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
            }
            Icon(Icons.Default.ChevronRight, null, tint = SC.Muted)
        }
    }
}

@Composable
private fun Header(a: JsonObject, freshQuote: JsonObject? = null) {
    val q = freshQuote ?: a.obj("quote")
    val cur = a.str("currency")
    ScCard {
        Text(a.str("name") ?: a.str("symbol") ?: "", style = MaterialTheme.typography.titleLarge)
        Text(listOfNotNull(a.str("sector"), a.str("industry"), a.str("market")).joinToString(" | "), style = MaterialTheme.typography.bodySmall, color = SC.Muted)
        Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(fmtPrice(q.num("price") ?: a.num("price"), cur), style = MaterialTheme.typography.headlineSmall)
            ChangeText(q.num("change"), q.num("change_pct"))
        }
        QuoteChips(q)
        q?.str("delay_label")?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = SC.Amber) }
        q?.str("as_of_utc")?.let { Text("Quote timestamp: $it", style = MaterialTheme.typography.bodySmall, color = SC.Muted) }
        Text("Auto-refreshes every 5 seconds during market sessions and every 30 seconds when closed; provider delays still apply.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
        q?.let { Text("Day range ${fmtNum(it.num("day_low"))} - ${fmtNum(it.num("day_high"))} | Volume ${fmtCompact(it.num("volume"))}", style = MaterialTheme.typography.bodySmall, color = SC.Muted) }
    }
}

@Composable
private fun VerdictSection(a: JsonObject) {
    val valid = a.bool("signal_valid") != false
    ScCard {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            ScoreBadge(a.num("score"), a.str("verdict"), 64)
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
                    VerdictChip(if (valid) a.str("verdict") else null)
                    RiskChip(a.str("risk_level"))
                }
                Text("Composite score ${a.num("score")?.let { String.format("%.1f", it) } ?: UNAVAILABLE} / 100", style = MaterialTheme.typography.bodyMedium)
                Text("Confidence ${a.num("confidence")?.let { String.format("%.0f%%", it) } ?: UNAVAILABLE} (data quality, separate from score)", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
                Text("Horizon: ${a.str("horizon") ?: UNAVAILABLE}", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
            }
        }
        if (!valid) Text(a.str("verdict_note") ?: "Signal withheld: not enough history to compute a reliable signal.", color = SC.Amber, style = MaterialTheme.typography.bodyMedium)
        a.str("summary")?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
        val dims = a.obj("dimensions"); val used = a.obj("weights_used")
        listOf("technical" to "Technical", "fundamental" to "Fundamental", "sentiment" to "News sentiment", "risk" to "Risk quality", "smart_money" to "Smart money (13F)").forEach { (k, label) ->
            val v = dims.num(k); val wgt = used.num(k)
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(label, Modifier.width(110.dp), style = MaterialTheme.typography.bodySmall, color = SC.Muted)
                MiniBar(v, if (v == null) SC.Neutral else if (v >= 65) SC.Green else if (v >= 40) SC.Amber else SC.Red, Modifier.weight(1f))
                Text((v?.let { String.format("%.0f", it) } ?: "n/a") + (wgt?.let { String.format("  (%.0f%%)", it * 100) } ?: ""), Modifier.width(78.dp), style = MaterialTheme.typography.bodySmall, textAlign = androidx.compose.ui.text.style.TextAlign.End)
            }
        }
        val missing = a.strs("unavailable_components")
        if (missing.isNotEmpty()) Text("Excluded from the score because data is unavailable: ${missing.joinToString()}. Remaining weights were rescaled; missing data is never counted as positive.", style = MaterialTheme.typography.bodySmall, color = SC.Amber)
        a.num("regime_adjustment")?.takeIf { it != 0.0 }?.let { Text("Market regime adjustment applied: ${it.toInt()} points.", style = MaterialTheme.typography.bodySmall, color = SC.Muted) }
        a.strs("confidence_factors").forEach { Text("Confidence: $it", style = MaterialTheme.typography.bodySmall, color = SC.Muted) }
        a.str("score_note")?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = SC.Muted) }
    }
}

@Composable
private fun ChartsSection(a: JsonObject, symbol: String, market: String) {
    val context = LocalContext.current
    var showAdvancedChart by remember { mutableStateOf(false) }
    val tradingViewSymbol = remember(symbol, market) {
        if (market == "CA") when {
            symbol.endsWith(".V", true) -> "TSXV:${symbol.removeSuffix(".V")}"
            symbol.endsWith(".CN", true) -> "CSE:${symbol.removeSuffix(".CN")}"
            else -> "TSX:${symbol.removeSuffix(".TO")}"
        } else symbol
    }
    var chartLoading by remember(symbol, market) { mutableStateOf(true) }
    val advancedChartUrl = remember(tradingViewSymbol) {
        "https://www.tradingview.com/widgetembed/?symbol=${Uri.encode(tradingViewSymbol)}&interval=D&theme=dark&style=1&withdateranges=1&hideideas=1&allow_symbol_change=true"
    }
    val all = remember(a) { parseBars(a.objs("chart")) }
    var range by remember { mutableStateOf(126) }
    var mode by remember { mutableStateOf(ChartMode.Line) }
    var sma by remember { mutableStateOf(true) }
    var bands by remember { mutableStateOf(false) }
    var sel by remember { mutableStateOf<Int?>(null) }
    val bars = remember(all, range) { all.takeLast(range) }
    LaunchedEffect(range) { sel = null }
    ScCard {
        Text("Price chart", style = MaterialTheme.typography.titleSmall)
        OutlinedButton(onClick = { showAdvancedChart = true }, modifier = Modifier.fillMaxWidth()) {
            Text("Open interactive TradingView chart")
        }
        OutlinedButton(
            onClick = {
                val url = "https://www.tradingview.com/chart/?symbol=${Uri.encode(tradingViewSymbol)}"
                val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
                runCatching { context.startActivity(intent) }
            },
            modifier = Modifier.fillMaxWidth(),
        ) { Text("Open in TradingView app / browser") }
        Text("Uses TradingView's free embedded widget. Some advanced features require a TradingView account or subscription.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
        if (showAdvancedChart) {
            Dialog(onDismissRequest = { showAdvancedChart = false }) {
                Surface(
                    modifier = Modifier.fillMaxWidth().fillMaxHeight(0.94f),
                    shape = MaterialTheme.shapes.large,
                    color = SC.Bg,
                ) {
                    Column(Modifier.fillMaxSize()) {
                        Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text("$symbol advanced chart", Modifier.weight(1f), style = MaterialTheme.typography.titleMedium)
                            TextButton(onClick = { showAdvancedChart = false }) { Text("Close") }
                        }
                        Box(Modifier.fillMaxSize()) {
                            AndroidView(
                                modifier = Modifier.fillMaxSize(),
                                factory = { ctx ->
                                    WebView(ctx).apply {
                                        settings.javaScriptEnabled = true
                                        settings.domStorageEnabled = true
                                        settings.databaseEnabled = true
                                        settings.cacheMode = WebSettings.LOAD_CACHE_ELSE_NETWORK
                                        settings.loadsImagesAutomatically = true
                                        settings.blockNetworkImage = false
                                        settings.mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
                                        settings.javaScriptCanOpenWindowsAutomatically = false
                                        settings.setSupportMultipleWindows(false)
                                        setLayerType(View.LAYER_TYPE_HARDWARE, null)
                                        overScrollMode = View.OVER_SCROLL_NEVER
                                        webViewClient = object : WebViewClient() {
                                            override fun onPageStarted(view: WebView?, url: String?, favicon: Bitmap?) {
                                                chartLoading = true
                                            }
                                            override fun onPageFinished(view: WebView?, url: String?) {
                                                chartLoading = false
                                            }
                                        }
                                        tag = advancedChartUrl
                                        loadUrl(advancedChartUrl)
                                    }
                                },
                                update = { view ->
                                    // Compose may recompose frequently; reload only when the ticker actually changes.
                                    if (view.tag != advancedChartUrl) {
                                        chartLoading = true
                                        view.tag = advancedChartUrl
                                        view.loadUrl(advancedChartUrl)
                                    }
                                },
                            )
                            if (chartLoading) {
                                Surface(
                                    modifier = Modifier.align(Alignment.Center),
                                    color = SC.Surface.copy(alpha = 0.96f),
                                    shape = MaterialTheme.shapes.large,
                                ) {
                                    Row(
                                        Modifier.padding(horizontal = 16.dp, vertical = 12.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                                    ) {
                                        CircularProgressIndicator(modifier = Modifier.size(20.dp), strokeWidth = 2.dp)
                                        Text("Loading chart…", color = SC.Text, style = MaterialTheme.typography.bodySmall)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
        if (all.size < 2) { Text("Not enough price history to draw a chart.", color = SC.Muted); return@ScCard }
        FlowRowCompat {
            listOf(21 to "1M", 63 to "3M", 126 to "6M", 252 to "1Y").forEach { (n, l) -> SelectChip(l, range == n) { range = n } }
            SelectChip("Line", mode == ChartMode.Line) { mode = ChartMode.Line }
            SelectChip("Candles", mode == ChartMode.Candles) { mode = ChartMode.Candles }
            SelectChip("SMA 20/50/200", sma) { sma = !sma }
            SelectChip("Bollinger", bands) { bands = !bands }
        }
        val b = sel?.let { bars.getOrNull(it) } ?: bars.last()
        Text(
            "${b.date}  O ${fmtNum(b.open)}  H ${fmtNum(b.high)}  L ${fmtNum(b.low)}  C ${fmtNum(b.close)}  Vol ${fmtCompact(b.volume)}",
            style = MaterialTheme.typography.labelMedium, color = SC.Text,
        )
        PriceChart(bars, mode, sma, bands, sel, { sel = it })
        if (sma) Text("SMA 20 (amber)  SMA 50 (blue)  SMA 200 (purple); a line only appears when enough history exists", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
        Text("Volume", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
        VolumeChart(bars, sel, { sel = it })
        Text("RSI (14)  ${b.rsi?.let { String.format("%.1f", it) } ?: UNAVAILABLE}", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
        RsiChart(bars, sel, { sel = it })
        Text("MACD ${fmtNum(b.macd, 3)}  signal ${fmtNum(b.macdSignal, 3)}  (blue = MACD, amber = signal, bars = histogram)", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
        MacdChart(bars, sel, { sel = it })
        Text("Touch or drag on a chart to read values. Chart data is daily and may be delayed.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
    }
}

@Composable
private fun TradePlanSection(a: JsonObject, vm: AppViewModel) {
    val tp = a.obj("trade_plan")
    val cur = a.str("currency")
    ScCard {
        Text("Trade plan (reference levels)", style = MaterialTheme.typography.titleSmall)
        if (tp == null || tp.el("stop_loss") == null) {
            Text("Trade levels are unavailable because there is not enough price history (ATR needs 14+ days).", color = SC.Muted)
            return@ScCard
        }
        val entry = tp.el("entry_range")?.asArrOrNull()?.map { it.asDouble }
        KV("Entry range", if (entry != null && entry.size == 2) "${fmtPrice(entry[0], cur)} - ${fmtPrice(entry[1], cur)}" else UNAVAILABLE)
        KV("Stop-loss", fmtPrice(tp.num("stop_loss"), cur), SC.Red)
        val rr = tp.obj("risk_reward")
        KV("Target 1", fmtPrice(tp.num("target_1"), cur) + "   R:R ${fmtNum(rr.num("t1"), 1)}", SC.Green)
        KV("Target 2", fmtPrice(tp.num("target_2"), cur) + "   R:R ${fmtNum(rr.num("t2"), 1)}", SC.Green)
        KV("Target 3", fmtPrice(tp.num("target_3"), cur) + "   R:R ${fmtNum(rr.num("t3"), 1)}", SC.Green)
        KV("Risk per share", fmtPrice(tp.num("risk_per_share"), cur))
        if (tp.bool("actionable") == false) Text("The current verdict is not Buy or better, so these levels are for reference only.", color = SC.Amber, style = MaterialTheme.typography.bodySmall)
        tp.str("note")?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = SC.Muted) }
        Text("How each level is calculated", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
        tp.strs("explanations").forEach { Text("- $it", style = MaterialTheme.typography.bodySmall) }
    }
    val e = a.obj("trade_plan")?.el("entry_range")?.asArrOrNull()?.map { it.asDouble }
    if (e != null && e.size == 2 && tp.num("stop_loss") != null) {
        Collapsible("Size this trade") { PositionSizer(vm, String.format("%.2f", (e[0] + e[1]) / 2), String.format("%.2f", tp.num("stop_loss"))) }
    }
}

@Composable
private fun ScenarioSection(a: JsonObject) {
    ScCard {
        Text("Bull and bear scenarios", style = MaterialTheme.typography.titleSmall)
        Text(a.str("bull_scenario") ?: UNAVAILABLE, style = MaterialTheme.typography.bodyMedium, color = SC.Green)
        a.strs("bull_case").forEach { Text("+ $it", style = MaterialTheme.typography.bodySmall) }
        Spacer(Modifier.height(2.dp))
        Text(a.str("bear_scenario") ?: UNAVAILABLE, style = MaterialTheme.typography.bodyMedium, color = SC.Red)
        a.strs("bear_case").forEach { Text("- $it", style = MaterialTheme.typography.bodySmall) }
        val risks = a.strs("key_risks")
        if (risks.isNotEmpty()) {
            Text("Key risks", style = MaterialTheme.typography.labelMedium, color = SC.Amber)
            risks.forEach { Text("! $it", style = MaterialTheme.typography.bodySmall) }
        }
    }
}

@Composable
private fun IndicatorSection(a: JsonObject, vm: AppViewModel, symbol: String, market: String) {
    val ind = a.obj("indicators") ?: return
    val ex = (vm.explain.collectAsState().value as? Load.Ok)?.obj?.obj("explanations")
    var showCrossReminder by remember { mutableStateOf(false) }
    val bullishChecks = listOfNotNull(
        (ind.num("close")?.let { close -> ind.num("sma_50")?.let { close > it } }),
        (ind.num("sma_50")?.let { fast -> ind.num("sma_200")?.let { fast > it } }),
        ind.num("macd_hist")?.let { it > 0 },
        ind.num("rsi_14")?.let { it in 50.0..70.0 },
        ind.num("adx_14")?.let { adx -> if (adx >= 25) (ind.num("plus_di") ?: 0.0) > (ind.num("minus_di") ?: 0.0) else null },
        ind.num("relative_strength_3m")?.let { it > 0 },
    ).count { it }
    val bearishChecks = listOfNotNull(
        (ind.num("close")?.let { close -> ind.num("sma_50")?.let { close < it } }),
        (ind.num("sma_50")?.let { fast -> ind.num("sma_200")?.let { fast < it } }),
        ind.num("macd_hist")?.let { it < 0 },
        ind.num("rsi_14")?.let { it < 45 },
        ind.num("adx_14")?.let { adx -> if (adx >= 25) (ind.num("minus_di") ?: 0.0) > (ind.num("plus_di") ?: 0.0) else null },
        ind.num("relative_strength_3m")?.let { it < 0 },
    ).count { it }
    Collapsible("Technical indicators", initiallyOpen = true) {
        if (a.bool("signal_valid") == false) Text("History is too short for a reliable technical signal. Raw values below may be partial.", color = SC.Amber, style = MaterialTheme.typography.bodySmall)
        val breakoutUp = ind.bool("breakout_up") == true
        val breakoutDown = ind.bool("breakout_down") == true
        val breakoutWarn = ind.bool("breakout_false_warning") == true
        val squeeze = ind.bool("bb_squeeze") == true
        ScCard {
            Text("Breakout monitor", style = MaterialTheme.typography.titleSmall)
            Text(
                when {
                    breakoutWarn -> "Possible false breakout: price has not confirmed the level with strong volume."
                    breakoutUp -> "Upside range breakout detected."
                    breakoutDown -> "Downside range breakdown detected."
                    squeeze -> "Bollinger squeeze: volatility is compressed; wait for a confirmed directional move."
                    else -> "No fresh 20-session range breakout. Levels update with each completed bar."
                },
                color = if (breakoutUp) SC.Green else if (breakoutDown || breakoutWarn) SC.Amber else SC.Muted,
                style = MaterialTheme.typography.bodyMedium,
            )
            Text(
                "Resistance: ${fmtNum(ind.num("breakout_level"))}  |  Support: ${fmtNum(ind.num("breakdown_level"))}",
                style = MaterialTheme.typography.bodySmall, color = SC.Muted,
            )
            Text(
                "Volume vs 20-bar average: ${ind.num("volume_ratio")?.let { String.format("%.2fx", it) } ?: UNAVAILABLE}  |  Confidence estimate: ${ind.num("breakout_confidence")?.let { "${it.toInt()}%" } ?: UNAVAILABLE}",
                style = MaterialTheme.typography.bodySmall, color = SC.Muted,
            )
            Text(
                "Pattern candidate: ${(ind.str("chart_pattern") ?: "none").replace('_', ' ')}  |  Heuristic strength: ${ind.num("pattern_strength")?.let { "${it.toInt()}%" } ?: "0%"}",
                style = MaterialTheme.typography.bodySmall, color = SC.Muted,
            )
        }
        ScCard {
            Text("Additional indicators", style = MaterialTheme.typography.titleSmall)
            listOf(
                "VWAP (20-bar)" to ind.num("vwap_20"),
                "Stochastic %K" to ind.num("stoch_k"),
                "Stochastic %D" to ind.num("stoch_d"),
                "Supertrend (10,3)" to ind.num("supertrend_10_3"),
                "Ichimoku Tenkan" to ind.num("ichimoku_tenkan"),
                "Ichimoku Kijun" to ind.num("ichimoku_kijun"),
                "Pivot" to ind.num("pivot"),
                "Pivot R1" to ind.num("pivot_r1"),
                "Pivot S1" to ind.num("pivot_s1"),
                "OBV" to ind.num("obv"),
            ).forEach { (label, value) ->
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text(label, style = MaterialTheme.typography.bodySmall, color = SC.Muted)
                    Text(fmtNum(value), style = MaterialTheme.typography.bodySmall)
                }
            }
            Text("Supertrend: ${if (ind.bool("supertrend_bull") == true) "Bullish" else if (ind.bool("supertrend_bull") == false) "Bearish" else "Unavailable"}", style = MaterialTheme.typography.bodySmall)
        }
        ScCard {
            Text("Technical setup", style = MaterialTheme.typography.titleSmall)
            val setupColor = if (bullishChecks > bearishChecks) SC.Green else if (bearishChecks > bullishChecks) SC.Red else SC.Amber
            Text(
                if (bullishChecks == 0 && bearishChecks == 0) "Not enough indicator data for a directional read"
                else if (bullishChecks > bearishChecks) "Bullish clues lead: $bullishChecks bullish / $bearishChecks bearish"
                else if (bearishChecks > bullishChecks) "Bearish clues lead: $bearishChecks bearish / $bullishChecks bullish"
                else "Mixed setup: $bullishChecks bullish / $bearishChecks bearish",
                color = setupColor, style = MaterialTheme.typography.labelLarge,
            )
            val macdRead = when {
                ind.bool("macd_cross_up") == true -> "MACD crossed above its signal line recently: a bullish momentum clue."
                ind.bool("macd_cross_down") == true -> "MACD crossed below its signal line recently: a bearish momentum clue."
                (ind.num("macd_hist") ?: 0.0) > 0 -> "MACD is above its signal line, but no recent cross is flagged."
                ind.num("macd_hist") != null -> "MACD is below its signal line, but no recent cross is flagged."
                else -> "MACD crossover is unavailable."
            }
            Text(macdRead, style = MaterialTheme.typography.bodySmall)
            val longCross = when {
                ind.bool("golden_cross") == true -> "A 50-day SMA golden cross was detected within the last 20 sessions. It is a lagging long-term clue."
                ind.bool("death_cross") == true -> "A 50-day SMA death cross was detected within the last 20 sessions. It is a lagging long-term clue."
                else -> "50/200-day trend: ${ind.str("trend_state") ?: UNAVAILABLE}"
            }
            Text(longCross, style = MaterialTheme.typography.bodySmall, color = SC.Muted)
            Text("These are rule-based clues, not a probability forecast. Crosses can lag or reverse; check whether trend, momentum, volume and risk agree.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
            OutlinedButton(onClick = { showCrossReminder = true }, modifier = Modifier.fillMaxWidth()) { Text("Set a line-cross reminder") }
        }
        if (showCrossReminder) {
            val choices = listOf(
                "macd_cross_up" to "MACD crosses above its signal line",
                "macd_cross_down" to "MACD crosses below its signal line",
                "golden_cross" to "SMA 50 crosses above SMA 200 (golden cross)",
                "death_cross" to "SMA 50 crosses below SMA 200 (death cross)",
            )
            AlertDialog(
                onDismissRequest = { showCrossReminder = false },
                title = { Text("Choose a crossing") },
                text = {
                    Column {
                        Text("Create a reminder for $symbol. Alerts are checked about hourly when background alerts are enabled.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
                        choices.forEach { (kind, label) ->
                            TextButton(onClick = {
                                vm.createAlert(symbol, market, kind, null, null)
                                showCrossReminder = false
                            }, modifier = Modifier.fillMaxWidth()) { Text(label) }
                        }
                    }
                },
                confirmButton = { TextButton(onClick = { showCrossReminder = false }) { Text("Close") } },
            )
        }
        @Composable fun block(title: String, key: String, rows: List<Pair<String, String>>) {
            Text(title, style = MaterialTheme.typography.labelMedium, color = SC.Blue)
            rows.forEach { (k, v) -> KV(k, v) }
            ex.str(key)?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = SC.Muted) }
        }
        block("RSI (14)", "rsi_14", listOf("RSI" to fmtNum(ind.num("rsi_14"), 1)))
        block("MACD", "macd", listOf("MACD" to fmtNum(ind.num("macd"), 3), "Signal" to fmtNum(ind.num("macd_signal"), 3), "Histogram" to fmtNum(ind.num("macd_hist"), 3),
            "Crossover" to (if (ind.bool("macd_cross_up") == true) "Bullish cross recently" else if (ind.bool("macd_cross_down") == true) "Bearish cross recently" else "None today")))
        block("Bollinger Bands (20, 2)", "bollinger", listOf("Upper" to fmtNum(ind.num("bb_upper")), "Middle" to fmtNum(ind.num("bb_middle")), "Lower" to fmtNum(ind.num("bb_lower")), "Width" to fmtPct(ind.num("bb_width_pct"), 1, false)))
        block("Simple moving averages", "sma", listOf("SMA 20" to fmtNum(ind.num("sma_20")), "SMA 50" to fmtNum(ind.num("sma_50")), "SMA 200" to fmtNum(ind.num("sma_200"))))
        block("Exponential moving averages", "ema", listOf("EMA 20" to fmtNum(ind.num("ema_20")), "EMA 50" to fmtNum(ind.num("ema_50")), "EMA 200" to fmtNum(ind.num("ema_200"))))
        block("ADX (14)", "adx_14", listOf("ADX" to fmtNum(ind.num("adx_14"), 1), "+DI / -DI" to "${fmtNum(ind.num("plus_di"), 1)} / ${fmtNum(ind.num("minus_di"), 1)}"))
        block("ATR (14)", "atr_14", listOf("ATR" to fmtNum(ind.num("atr_14")), "ATR % of price" to fmtPct(ind.num("atr_pct"), 2, false)))
        block("Volume", "volume_ratio", listOf("Volume vs 20-day average" to (fmtNum(ind.num("volume_ratio")) + "x" + if (ind.bool("volume_ratio_partial_day") == true) " (day in progress)" else ""), "20-day vs 60-day volume trend" to (fmtNum(ind.num("volume_trend_20_60")) + "x")))
        block("Support and resistance", "support_resistance", listOf("Support (20d / 60d)" to "${fmtNum(ind.num("support_20"))} / ${fmtNum(ind.num("support_60"))}", "Resistance (20d / 60d)" to "${fmtNum(ind.num("resistance_20"))} / ${fmtNum(ind.num("resistance_60"))}"))
        block("Golden / death cross", "cross", listOf("Trend state" to (ind.str("trend_state") ?: UNAVAILABLE), "Golden cross" to (ind.bool("golden_cross")?.let { if (it) "Yes" else "No" } ?: UNAVAILABLE), "Death cross" to (ind.bool("death_cross")?.let { if (it) "Yes" else "No" } ?: UNAVAILABLE)))
        block("Relative strength (3 months)", "relative_strength_3m", listOf("Vs benchmark" to (ind.num("relative_strength_3m")?.let { String.format("%+.1f pts", it) } ?: UNAVAILABLE)))
        Text("Based on ${ind.num("bars")?.toInt() ?: "?"} daily bars.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
    }
}

@Composable
private fun FundamentalSection(a: JsonObject) {
    val f = a.obj("fundamentals") ?: JsonObject()
    val cur = a.str("currency")
    Collapsible("Fundamentals", initiallyOpen = true) {
        if (a.bool("fundamentals_available") == false) Text("Fundamentals could not be retrieved. They are marked Unavailable and excluded from the score, not assumed to be good.", color = SC.Amber, style = MaterialTheme.typography.bodySmall)
        KV("Market cap", fmtCompact(f.num("market_cap"), cur))
        KV("P/E (trailing)", fmtNum(f.num("pe"), 1))
        KV("Forward P/E", fmtNum(f.num("forward_pe"), 1), note = if (f.num("forward_pe") == null) "Needs analyst estimates (not in free statement data)" else null)
        KV("PEG", fmtNum(f.num("peg")), note = "Trailing P/E divided by net income growth")
        KV("P/B", fmtNum(f.num("pb")))
        KV("EV/EBITDA", fmtNum(f.num("ev_ebitda"), 1))
        KV("ROE", fmtRatioPct(f.num("roe")))
        KV("ROIC (approx.)", fmtRatioPct(f.num("roic")))
        KV("Debt / equity", fmtNum(f.num("debt_equity")))
        KV("Free cash flow (TTM)", fmtCompact(f.num("fcf"), cur))
        KV("Gross margin", fmtRatioPct(f.num("gross_margin")))
        KV("Operating margin", fmtRatioPct(f.num("operating_margin")))
        KV("Net margin", fmtRatioPct(f.num("net_margin")))
        KV("Revenue growth (YoY)", fmtRatioPct(f.num("revenue_growth")))
        KV("EPS / earnings growth (YoY)", fmtRatioPct(f.num("earnings_growth")))
        KV("Dividend yield", fmtRatioPct(f.num("dividend_yield"), 2))
        KV("Dividend payout ratio", fmtRatioPct(f.num("payout_ratio")), note = "Sustainable below roughly 60-70% of earnings")
        KV("FCF dividend coverage", f.num("dividend_fcf_coverage")?.let { String.format("%.1fx", it) } ?: UNAVAILABLE, note = "Above 1.0x means free cash flow covers the dividend")
        KV("Beta", fmtNum(f.num("beta")))
        f.str("next_earnings")?.let { KV("Next earnings", it) }
        f.str("derived_basis")?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = SC.Muted) }
        a.strs("fundamental_reasons").forEach { Text("- $it", style = MaterialTheme.typography.bodySmall) }
    }
}

@Composable
private fun PeerSection(a: JsonObject) {
    val peers = a.objs("peer_comparison")
    val f = a.obj("fundamentals")
    Collapsible("Sector peers (${a.str("sector") ?: "sector unavailable"})") {
        if (peers.isEmpty()) { Text("No peer data available right now.", color = SC.Muted); return@Collapsible }
        Row { listOf("", "P/E", "ROE", "Rev gr.").forEachIndexed { i, h -> Text(h, Modifier.weight(if (i == 0) 1.2f else 1f), style = MaterialTheme.typography.labelMedium, color = SC.Muted) } }
        val rows = listOf(JsonObject().apply { addProperty("symbol", a.str("symbol") + " (this)"); f.num("pe")?.let { addProperty("pe", it) }; f.num("roe")?.let { addProperty("roe", it) }; f.num("revenue_growth")?.let { addProperty("revenue_growth", it) } }) + peers
        rows.forEach { p ->
            Row(Modifier.padding(vertical = 2.dp)) {
                Text(displaySymbol(p.str("symbol") ?: ""), Modifier.weight(1.2f), style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(fmtNum(p.num("pe"), 1), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                Text(fmtRatioPct(p.num("roe"), 0), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
                Text(fmtRatioPct(p.num("revenue_growth"), 0), Modifier.weight(1f), style = MaterialTheme.typography.bodySmall)
            }
        }
        Text("Peers are same-sector stocks from the market's starter basket. Not a complete industry comparison.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
    }
}

@Composable
private fun SentimentSection(a: JsonObject) {
    val s = a.obj("sentiment")
    Collapsible("News sentiment", initiallyOpen = true) {
        if (s == null || s.num("score") == null) { Text("Sentiment is unavailable because no headlines could be retrieved. It is excluded from the score.", color = SC.Muted); return@Collapsible }
        KV("Sentiment score", String.format("%.0f / 100  (%s)", s.num("score"), s.str("label") ?: ""))
        s.str("summary")?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
        val flags = s.strs("flags")
        if (flags.isNotEmpty()) FlowRowCompat { flags.forEach { Chip(it, SC.Amber) } }
        val drivers = s.objs("drivers")
        if (drivers.isNotEmpty()) {
            Text("Headlines that moved the score most", style = MaterialTheme.typography.labelMedium, color = SC.Blue)
            drivers.forEach { NewsRow(it) }
        }
        Text("Method: ${s.str("method") ?: "keyword model"}. Optional AI summaries are off unless the server owner enables them.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
        val others = a.objs("news").filter { n -> drivers.none { it.str("title") == n.str("title") } }
        if (others.isNotEmpty()) { Text("Other recent headlines", style = MaterialTheme.typography.labelMedium, color = SC.Muted); others.take(5).forEach { NewsRow(it) } }
    }
}

@Composable
private fun SmartMoneySection(a: JsonObject) {
    val smart = a.obj("smart_money") ?: return
    val context = LocalContext.current
    Collapsible("Smart money / institutional holdings") {
        if (smart.bool("available") != true) {
            Text(smart.str("note") ?: "Institutional holdings data is currently unavailable.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
            Text("Source: SEC EDGAR public Form 13F filings. Canadian listings are not currently covered by this feed.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
            return@Collapsible
        }
        KV("Latest report quarter", smart.str("report_date") ?: UNAVAILABLE)
        KV("Reported ownership context", smart.num("score")?.let { String.format("%.0f / 100", it) } ?: UNAVAILABLE,
            note = "Based on selected managers' quarterly filings. It is not a probability of profit and does not change the StockScope score.")
        KV("Reported activity", "${smart.num("new_count")?.toInt() ?: 0} new / ${smart.num("added_count")?.toInt() ?: 0} added / ${smart.num("reduced_count")?.toInt() ?: 0} reduced / ${smart.num("exited_count")?.toInt() ?: 0} exited")
        smart.objs("activity").forEach { item ->
            ScCard {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                        Text(item.str("manager") ?: "Institutional manager", style = MaterialTheme.typography.titleSmall)
                        Text(item.str("action") ?: "Reported holding", style = MaterialTheme.typography.bodyMedium,
                            color = when {
                                item.str("action")?.startsWith("New") == true || item.str("action") == "Added" -> SC.Green
                                item.str("action") == "Reduced" || item.str("action")?.startsWith("Exited") == true -> SC.Red
                                else -> SC.Muted
                            })
                        Text("Report: ${item.str("report_date") ?: UNAVAILABLE} · Filed: ${item.str("filed_date") ?: UNAVAILABLE}",
                            style = MaterialTheme.typography.bodySmall, color = SC.Muted)
                        item.num("current_value_usd")?.let { Text("Reported value: ${fmtCompact(it)} USD", style = MaterialTheme.typography.bodySmall) }
                    }
                    item.str("filing_url")?.let { url ->
                        TextButton(onClick = { runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) } }) {
                            Text("SEC filing")
                        }
                    }
                }
            }
        }
        Text(smart.str("note") ?: "", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
        Text("Important: Form 13F is a quarterly snapshot filed up to 45 days after quarter-end. It does not show a manager's live trades, full portfolio, or short positions. A reported reduction is not necessarily a bearish forecast.",
            style = MaterialTheme.typography.bodySmall, color = SC.Amber)
    }
}

@Composable
private fun MarketSection(a: JsonObject) {
    val m = a.obj("market_context") ?: return
    Collapsible("Market context") {
        val regime = m.str("regime")
        Row(verticalAlignment = Alignment.CenterVertically) { Text("Regime", Modifier.weight(1f), color = SC.Muted); Chip(regime ?: "Unavailable", when (regime) { "Bull" -> SC.Green; "Bear" -> SC.Red; else -> SC.Amber }) }
        KV("VIX", fmtNum(m.num("vix")), note = m.str("risk_note"))
        m.obj("breadth")?.let { KV("Breadth proxy", fmtPct(it.num("pct"), 0, false), note = it.str("note")) }
        val fred = m.obj("macro")?.obj("fred")
        fred?.let { f ->
            listOf("fed_funds_rate" to "Fed funds rate", "10y_yield" to "10-year Treasury", "2y_yield" to "2-year Treasury", "10y_2y_spread" to "10y-2y spread", "inflation_yoy_pct" to "CPI inflation (YoY)", "unemployment" to "Unemployment").forEach { (k, l) ->
                KV(l, f.obj(k)?.num("value")?.let { String.format("%.2f%%", it) } ?: UNAVAILABLE, note = f.obj(k)?.str("date")?.let { "as of $it" })
            }
        }
        m.strs("macro_risk_flags").forEach { Text("Macro: $it", style = MaterialTheme.typography.bodySmall, color = SC.Amber) }
        val un = m.strs("unavailable") + m.obj("macro")?.strs("unavailable").orEmpty()
        if (un.isNotEmpty()) Text("Unavailable macro data: ${un.joinToString()}", style = MaterialTheme.typography.bodySmall, color = SC.Amber)
    }
}

@Composable
private fun EvidenceSection(a: JsonObject) {
    val ev = a.objs("evidence")
    if (ev.isEmpty()) return
    Collapsible("Supporting evidence (${ev.size})") {
        ev.forEach { Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) { Chip(it.str("category") ?: "", SC.Blue); Text(it.str("text") ?: "", style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f)) } }
    }
}

@Composable
private fun BacktestSection(a: JsonObject, vm: AppViewModel, symbol: String, market: String) {
    val state by vm.backtest.collectAsState()
    var horizon by remember { mutableStateOf(20) }
    var threshold by remember { mutableStateOf(65f) }
    Collapsible("Backtest") {
        Text("Tests the technical signal only, using past data. Entry next open, ATR stop and target, 10 bps cost plus 5 bps slippage per side.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
        Text("Holding period (days)", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
        FlowRowCompat { listOf(10, 20, 60, 120).forEach { SelectChip("$it", horizon == it) { horizon = it } } }
        Text("Signal threshold: ${threshold.toInt()} technical score", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
        Slider(threshold, { threshold = it }, valueRange = 50f..90f)
        Button(onClick = { vm.runBacktest(symbol, market, horizon, threshold.toInt()) }, modifier = Modifier.fillMaxWidth()) { Text("Run backtest") }
        when (val st = state) {
            Load.Loading -> LoadingBox("Running backtest on up to 10 years of daily data...")
            is Load.Err -> Text(st.message, color = SC.Red)
            is Load.Ok -> BacktestResult(st.obj, a.str("currency"))
            else -> {}
        }
    }
}

@Composable
private fun BacktestResult(b: JsonObject, cur: String?) {
    val n = b.num("trade_count")?.toInt() ?: 0
    if (n == 0) { Text("No trades met the signal threshold in this period.", color = SC.Amber); b.strs("warnings").forEach { Text(it, style = MaterialTheme.typography.bodySmall, color = SC.Amber) }; return }
    KV("Test window", b.el("test_window")?.asArrOrNull()?.joinToString(" to ") { it.asString } ?: UNAVAILABLE)
    KV("Trades", "$n")
    KV("Win rate", fmtPct(b.num("win_rate_pct"), 1, false))
    KV("Average return per trade", fmtPct(b.num("avg_return_pct")), SC.change(b.num("avg_return_pct")))
    KV("Median / best / worst", "${fmtPct(b.num("median_return_pct"), 1)} / ${fmtPct(b.num("best_return_pct"), 1)} / ${fmtPct(b.num("worst_return_pct"), 1)}")
    KV("Profit factor", fmtNum(b.num("profit_factor")), note = b.str("profit_factor_note"))
    KV("Max drawdown", fmtPct(b.num("max_drawdown_pct"), 1, false), SC.Red)
    KV("Average holding period", (b.num("avg_holding_days")?.let { String.format("%.1f days", it) } ?: UNAVAILABLE))
    KV("Strategy compounded return", fmtPct(b.num("total_compounded_return_pct"), 1))
    KV("Buy and hold, same period", fmtPct(b.num("buy_and_hold_return_pct"), 1), note = "Compare: the strategy is only invested part of the time")
    b.obj("in_sample")?.let { KV("First 60% of trades (in-sample)", "win ${fmtPct(it.num("win_rate_pct"), 0, false)} | avg ${fmtPct(it.num("avg_return_pct"))} | ${it.num("trade_count")?.toInt()} trades") }
    b.obj("out_of_sample")?.let { KV("Last 40% of trades (out-of-sample)", "win ${fmtPct(it.num("win_rate_pct"), 0, false)} | avg ${fmtPct(it.num("avg_return_pct"))} | ${it.num("trade_count")?.toInt()} trades") }
    b.strs("warnings").forEach { Text("Warning: $it", style = MaterialTheme.typography.bodySmall, color = SC.Amber) }
    Text("Latest trades", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
    b.objs("trades").takeLast(8).reversed().forEach { t ->
        Row { Text("${t.str("entry_date")}  ${t.str("outcome") ?: ""}", Modifier.weight(1f), style = MaterialTheme.typography.bodySmall); Text(fmtPct(t.num("return_pct")), color = SC.change(t.num("return_pct")), style = MaterialTheme.typography.bodySmall) }
    }
    Text(b.str("methodology") ?: "", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
    Text("Past performance does not guarantee future results. Backtests ignore taxes, liquidity limits and real execution and can be fitted to history.", style = MaterialTheme.typography.bodySmall, color = SC.Amber)
}

@Composable
private fun SourcesSection(a: JsonObject) {
    val s = a.obj("sources")
    Collapsible("Data sources and coverage") {
        KV("Data coverage", a.num("data_coverage")?.let { String.format("%.0f%%", it) } ?: UNAVAILABLE)
        KV("Prices", s.str("prices") ?: UNAVAILABLE)
        KV("Quote", s.str("quote") ?: UNAVAILABLE, note = "as of " + fmtTimestamp(s.str("quote_as_of")))
        KV("Fundamentals", s.strs("fundamentals").joinToString().ifBlank { UNAVAILABLE })
        KV("News", s.strs("news").joinToString().ifBlank { UNAVAILABLE })
        KV("Macro", s.strs("macro").joinToString().ifBlank { UNAVAILABLE })
        if (s.bool("stale") == true) Text("Some data is stale (served from the last good cache).", color = SC.Amber, style = MaterialTheme.typography.bodySmall)
        KV("Analysis generated", fmtTimestamp(a.str("generated_at_utc")))
    }
}
