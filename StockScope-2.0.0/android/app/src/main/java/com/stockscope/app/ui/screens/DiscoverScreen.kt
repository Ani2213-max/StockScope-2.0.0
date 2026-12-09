package com.stockscope.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import com.google.gson.JsonObject
import com.stockscope.app.data.*
import com.stockscope.app.ui.*
import com.stockscope.app.ui.theme.SC
import com.stockscope.app.vm.AppViewModel

@Composable
fun SymbolSearch(market: String, onGo: (String) -> Unit, modifier: Modifier = Modifier) {
    var text by remember { mutableStateOf("") }
    val go = { if (text.isNotBlank()) { onGo(text.trim().uppercase()); text = "" } }
    OutlinedTextField(
        value = text, onValueChange = { text = it.take(20) }, singleLine = true, modifier = modifier.fillMaxWidth(),
        label = { Text(if (market == "IN") "Ticker (e.g. RELIANCE, TCS, INFY.BO)" else "Ticker (e.g. NVDA, AAPL, MSFT)") },
        trailingIcon = { IconButton(onClick = go) { Icon(Icons.Default.Search, "Research") } },
        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters, imeAction = ImeAction.Search),
        keyboardActions = KeyboardActions(onSearch = { go() }),
    )
}

@Composable
fun DiscoverScreen(vm: AppViewModel, openStock: (String, String) -> Unit) {
    val market by vm.market.collectAsState()
    val top by vm.discover.collectAsState()
    val low by vm.lowRisk.collectAsState()
    val scans by vm.scans.collectAsState()
    LaunchedEffect(market) { vm.loadDiscover() }
    Page("Discover", vm, showMarket = true, onRefresh = { vm.loadDiscover() }) {
        SymbolSearch(market, onGo = { openStock(it, market) })
        Text(
            if (market == "IN") "India: use NSE tickers (RELIANCE, TCS) or add .BO for BSE (RELIANCE.BO)." else "Search any US-listed ticker for a full research report.",
            style = MaterialTheme.typography.bodySmall, color = SC.Muted,
        )

        SectionTitle("Scans")
        ScCard {
            val runs = (scans as? com.stockscope.app.vm.Load.Ok)?.obj?.objs("runs").orEmpty()
            val universes = if (market == "IN") listOf("NIFTY50" to "Nifty 50", "SENSEX30" to "Sensex 30 (BSE)") else listOf("SP500" to "S&P 500 starter basket", "NASDAQ100" to "NASDAQ 100 starter basket")
            universes.forEach { (id, name) ->
                val run = runs.firstOrNull { it.str("universe") == id }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(name, style = MaterialTheme.typography.titleSmall)
                        ScanStatusLine(run, "Status")
                    }
                    OutlinedButton(onClick = { vm.runScan(id) }, contentPadding = PaddingValues(horizontal = 12.dp)) { Text("Run now") }
                }
            }
            Text(
                "Scans analyse each stock with the full engine (about 1 second per stock, so a basket takes a few minutes). The server also runs scans daily. " +
                    "Baskets are curated starter lists, not guaranteed current index membership. StockScope never trades automatically.",
                style = MaterialTheme.typography.bodySmall, color = SC.Muted,
            )
        }

        SectionTitle("Top ranked ideas")
        RankedList(top, openStock, "No scanned stocks yet. Run a scan above; ideas are ranked by composite score.") { vm.loadDiscover() }

        SectionTitle("Lower-risk candidates")
        RankedList(low, openStock, "No lower-risk candidates in the latest scans.") { vm.loadDiscover() }
    }
}

@Composable
fun RankedList(state: com.stockscope.app.vm.Load, openStock: (String, String) -> Unit, empty: String, retry: () -> Unit) {
    LoadView(state, retry) { o ->
        val rows = o.objs("results")
        if (rows.isEmpty()) EmptyNote(empty)
        rows.forEach { s -> StockRow(s) { openStock(s.str("symbol") ?: "", s.str("market") ?: "US") } }
        o.str("note")?.let { if (rows.isNotEmpty()) Text(it, style = MaterialTheme.typography.bodySmall, color = SC.Muted) }
    }
}
