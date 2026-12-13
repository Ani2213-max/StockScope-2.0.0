package com.stockscope.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.google.gson.JsonObject
import com.stockscope.app.data.*
import com.stockscope.app.ui.*
import com.stockscope.app.ui.theme.SC
import com.stockscope.app.vm.AppViewModel

@Composable
fun HomeScreen(vm: AppViewModel, openStock: (String, String) -> Unit, openDiscover: () -> Unit = {}) {
    val market by vm.market.collectAsState()
    val state by vm.home.collectAsState()
    LaunchedEffect(market) {
        vm.loadHome()
        while (true) {
            kotlinx.coroutines.delay(30_000)
            vm.loadHome()
        }
    }
    Page("StockScope", vm, showMarket = true, onRefresh = { vm.loadHome() }) {
        OutlinedButton(onClick = openDiscover, modifier = Modifier.fillMaxWidth()) { Text("Discover ranked stock ideas") }
        LoadView(state, { vm.loadHome() }) { h ->
            SectionTitle("Market overview")
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                items(h.objs("indices")) { IndexCard(it) }
            }
            h.obj("market_sentiment")?.let { SentimentCard(it) }

            SectionTitle("Top opportunities")
            val top = h.objs("top_opportunities")
            if (top.isEmpty()) EmptyNote("No ranked ideas yet. Open Discover and run a scan, or wait for the daily scan. Nothing is shown rather than guessed.")
            top.take(5).forEach { s -> StockRow(s) { openStock(s.str("symbol") ?: "", s.str("market") ?: market) } }

            val movers = h.obj("movers")
            val gainers = movers.objs("gainers"); val losers = movers.objs("losers")
            if (gainers.isNotEmpty() || losers.isNotEmpty()) {
                SectionTitle("Biggest movers (scanned stocks)")
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    MoverColumn("Gainers", gainers, Modifier.weight(1f), openStock)
                    MoverColumn("Losers", losers, Modifier.weight(1f), openStock)
                }
            }

            SectionTitle("Watchlist performance")
            val wl = h.objs("watchlist")
            if (wl.isEmpty()) EmptyNote("Your watchlist is empty. Add stocks from any research screen.")
            wl.forEach { w ->
                val q = w.obj("quote")
                ScCard(onClick = { openStock(w.str("symbol") ?: "", w.str("market") ?: market) }) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(displaySymbol(w.str("symbol") ?: ""), fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                        Text(fmtPrice(q.num("price"), q.str("currency")), fontWeight = FontWeight.SemiBold)
                        Spacer(Modifier.width(10.dp))
                        ChangeText(null, q.num("change_pct"))
                    }
                    QuoteChips(q)
                }
            }

            SectionTitle("Latest market news")
            h.objs("news").take(8).forEach { NewsRow(it) }

            SectionTitle("Scan status")
            val runs = h.objs("scans")
            if (runs.isEmpty()) Text("No scans have run for this market yet.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
            runs.forEach { ScanStatusLine(it, it.str("universe") ?: "Scan") }
        }
    }
}

@Composable
fun IndexCard(i: JsonObject) {
    ScCard(Modifier.width(190.dp)) {
        Text(i.str("label") ?: i.str("symbol") ?: "", style = MaterialTheme.typography.labelMedium, color = SC.Muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text(fmtNum(i.num("price")), style = MaterialTheme.typography.titleLarge)
        ChangeText(i.num("change"), i.num("change_pct"))
        QuoteChips(i)
    }
}

@Composable
fun SentimentCard(s: JsonObject) {
    ScCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Market regime", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
            val regime = s.str("regime")
            Chip(regime ?: "Unavailable", when (regime) { "Bull" -> SC.Green; "Bear" -> SC.Red; "Sideways" -> SC.Amber; else -> SC.Neutral }, filled = regime != null)
        }
        KV("VIX (volatility index)", fmtNum(s.num("vix")), note = s.str("risk_note"))
        s.obj("breadth")?.let { b ->
            KV("Breadth (sector ETFs above 50-day)", b.num("pct")?.let { String.format("%.0f%%", it) } ?: UNAVAILABLE, note = b.str("note"))
        }
        s.obj("headline_sentiment")?.let { KV("Headline sentiment", (it.str("label") ?: UNAVAILABLE) + (it.num("score")?.let { n -> String.format(" (%.0f/100)", n) } ?: "")) }
        s.strs("macro_flags").forEach { Text("Macro: $it", style = MaterialTheme.typography.bodySmall, color = SC.Amber) }
    }
}

@Composable
fun MoverColumn(title: String, items: List<JsonObject>, modifier: Modifier, openStock: (String, String) -> Unit) {
    ScCard(modifier) {
        Text(title, style = MaterialTheme.typography.titleSmall)
        if (items.isEmpty()) Text(UNAVAILABLE, color = SC.Muted)
        items.take(4).forEach { s ->
            Row(Modifier.fillMaxWidth().padding(vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
                TextButton(onClick = { openStock(s.str("symbol") ?: "", s.str("market") ?: "US") }, contentPadding = PaddingValues(0.dp), modifier = Modifier.weight(1f)) {
                    Text(displaySymbol(s.str("symbol") ?: ""), color = SC.Text, fontWeight = FontWeight.Bold, modifier = Modifier.fillMaxWidth())
                }
                ChangeText(null, s.num("change_pct"))
            }
        }
    }
}

@Composable
fun NewsRow(n: JsonObject) {
    val uri = LocalUriHandler.current
    val impact = n.num("impact")
    ScCard(onClick = { n.str("url")?.let { runCatching { uri.openUri(it) } } }) {
        Text(n.str("title") ?: "", style = MaterialTheme.typography.bodyMedium, maxLines = 3, overflow = TextOverflow.Ellipsis)
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
            Text((n.str("source") ?: "") + " | " + (n.str("published_at")?.take(25) ?: ""), style = MaterialTheme.typography.bodySmall, color = SC.Muted, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (impact != null && impact != 0.0) Chip(if (impact > 0) "Positive" else "Negative", if (impact > 0) SC.Green else SC.Red)
        }
    }
}
