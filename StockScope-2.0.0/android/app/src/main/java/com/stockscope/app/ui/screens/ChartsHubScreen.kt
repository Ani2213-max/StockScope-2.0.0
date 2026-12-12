package com.stockscope.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ShowChart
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

/** Fast chart launcher: company-name and ticker search plus tracked symbols. */
@Composable
fun ChartsHubScreen(vm: AppViewModel, openStock: (String, String) -> Unit) {
    val state by vm.watchlist.collectAsState()
    val market by vm.market.collectAsState()
    LaunchedEffect(market) { vm.loadWatchlist() }
    Page("Charts", vm, onRefresh = { vm.loadWatchlist() }) {
        ScCard {
            Text("Find a stock chart", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
            SymbolSearch(market, vm, onGo = openStock, showFilters = true)
            Text("Search by company, brand or ticker. Select a result to open its chart, indicators and research.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
        }
        ScCard {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Icon(Icons.Default.ShowChart, contentDescription = null, tint = SC.Blue, modifier = Modifier.size(28.dp))
                Column(Modifier.weight(1f)) {
                    Text("Chart workspace", fontWeight = FontWeight.Bold)
                    Text("Open a symbol for price history, technical indicators and research.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
                }
            }
        }
        SectionTitle("Your symbols")
        LoadView(state, { vm.loadWatchlist() }) { o ->
            val items = o.objs("items")
            if (items.isEmpty()) {
                EmptyNote("Your watchlist is empty. Add a ticker in Watchlist to see it here.")
            } else {
                items.forEach { item ->
                    val symbol = item.str("symbol") ?: return@forEach
                    val quote = item.obj("quote")
                    ScCard(onClick = { openStock(symbol, item.str("market") ?: market) }) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                Text(displaySymbol(symbol), fontWeight = FontWeight.Bold)
                                Text(quote.str("name") ?: "Open chart and indicators", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
                            }
                            Column(horizontalAlignment = Alignment.End) {
                                Text(fmtPrice(quote.num("price"), quote.str("currency")), fontWeight = FontWeight.SemiBold)
                                ChangeText(null, quote.num("change_pct"))
                            }
                        }
                    }
                }
            }
        }
        Text("Prices are provided by Yahoo Finance; availability and delay depend on the instrument and exchange.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
    }
}
