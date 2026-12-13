package com.stockscope.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.stockscope.app.data.*
import com.stockscope.app.ui.*
import com.stockscope.app.ui.theme.SC
import com.stockscope.app.vm.AppViewModel

@Composable
fun WatchlistScreen(vm: AppViewModel, openStock: (String, String) -> Unit) {
    val market by vm.market.collectAsState()
    val state by vm.watchlist.collectAsState()
    LaunchedEffect(market) {
        vm.loadWatchlist()
        while (true) {
            kotlinx.coroutines.delay(15_000)
            vm.loadWatchlist()
        }
    }
    Page("Watchlist", vm, showMarket = true, onRefresh = { vm.loadWatchlist() }) {
        SymbolSearch(market, vm, onGo = { symbol, selectedMarket -> vm.addToWatchlist(symbol, selectedMarket) })
        Text("Watchlist quotes refresh every 15 seconds. Check each quote's venue label and timestamp for freshness.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
        LoadView(state, { vm.loadWatchlist() }) { o ->
            val items = o.objs("items")
            if (items.isEmpty()) EmptyNote("No stocks yet.")
            else OutlinedButton(onClick = { vm.runScan("WATCHLIST") }, modifier = Modifier.fillMaxWidth()) { Text("Scan my watchlist now") }
            items.forEach { w ->
                val q = w.obj("quote")
                val sym = w.str("symbol") ?: ""
                ScCard(onClick = { openStock(sym, w.str("market") ?: market) }) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(displaySymbol(sym), fontWeight = FontWeight.Bold, style = MaterialTheme.typography.titleMedium)
                            Text(q.str("name") ?: "", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
                        }
                        Column(horizontalAlignment = Alignment.End) {
                            Text(fmtPrice(q.num("price"), q.str("currency")), fontWeight = FontWeight.SemiBold)
                            ChangeText(null, q.num("change_pct"))
                        }
                        IconButton(onClick = { vm.removeFromWatchlist(sym, w.str("market") ?: market) }) { Icon(Icons.Default.Delete, "Remove", tint = SC.Muted) }
                    }
                    QuoteChips(q)
                    w.num("score")?.let { Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) { VerdictChip(w.str("verdict")); Chip("Score " + String.format("%.0f", it), SC.Neutral); RiskChip(w.str("risk_level")) } }
                }
            }
        }
    }
}
