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
import com.stockscope.app.data.*
import com.stockscope.app.ui.*
import com.stockscope.app.ui.theme.SC
import com.stockscope.app.vm.AppViewModel
import com.stockscope.app.vm.Load

@Composable
fun SymbolSearch(
    market: String,
    vm: AppViewModel,
    onGo: (String, String) -> Unit,
    modifier: Modifier = Modifier,
    showFilters: Boolean = false,
) {
    var text by remember { mutableStateOf("") }
    val results by vm.stockSearch.collectAsState()
    var marketFilter by remember { mutableStateOf("All") }
    var typeFilter by remember { mutableStateOf("All") }
    var exchangeFilter by remember { mutableStateOf("All") }
    var sortFilter by remember { mutableStateOf("Relevance") }
    var filtersExpanded by remember { mutableStateOf(false) }
    val go = { if (text.isNotBlank()) vm.searchStocks(text) }

    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedTextField(
            value = text, onValueChange = { text = it.take(80) },
            singleLine = true, modifier = Modifier.fillMaxWidth(),
            label = { Text("Search company name or ticker") },
            placeholder = { Text("Try Apple, SanDisk, NVIDIA, SHOP...") },
            leadingIcon = { Icon(Icons.Default.Search, contentDescription = null) },
            trailingIcon = {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (text.isNotEmpty()) IconButton(onClick = { text = ""; vm.clearStockSearch() }) { Text("×") }
                    IconButton(onClick = go) { Icon(Icons.Default.Search, "Search stocks") }
                }
            },
            keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.None, imeAction = ImeAction.Search),
            keyboardActions = KeyboardActions(onSearch = { go() }),
            colors = OutlinedTextFieldDefaults.colors(
                focusedTextColor = SC.Text, unfocusedTextColor = SC.Text,
                focusedContainerColor = SC.Surface, unfocusedContainerColor = SC.Surface,
                focusedBorderColor = SC.Blue, unfocusedBorderColor = SC.Outline,
                focusedLabelColor = SC.Blue, unfocusedLabelColor = SC.Muted,
                cursorColor = SC.Blue,
            ),
        )
        if (showFilters) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Search filters", style = MaterialTheme.typography.labelLarge, color = SC.Text, modifier = Modifier.weight(1f))
                TextButton(onClick = { filtersExpanded = !filtersExpanded }) {
                    Text(if (filtersExpanded) "Hide" else "Show filters")
                }
            }
            if (filtersExpanded) {
                ScCard {
                    Text("Market", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
                    FlowRowCompat {
                        listOf("All", "US", "Canada").forEach { item ->
                            SelectChip(item, marketFilter == item) { marketFilter = item; exchangeFilter = "All" }
                        }
                    }
                    Text("Security type", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
                    FlowRowCompat {
                        listOf("All", "Stocks", "ETFs").forEach { item ->
                            SelectChip(item, typeFilter == item) { typeFilter = item }
                        }
                    }
                    Text("Exchange", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
                    val availableExchanges = ((results as? Load.Ok)?.obj?.objs("results").orEmpty())
                        .filter { marketFilter == "All" || it.str("market") == if (marketFilter == "Canada") "CA" else marketFilter }
                        .mapNotNull { it.str("exchange")?.takeIf(String::isNotBlank) }.distinct().sorted()
                    FlowRowCompat {
                        SelectChip("All exchanges", exchangeFilter == "All") { exchangeFilter = "All" }
                        availableExchanges.take(8).forEach { ex ->
                            SelectChip(ex, exchangeFilter == ex) { exchangeFilter = ex }
                        }
                    }
                    Text("Sort results", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
                    FlowRowCompat {
                        listOf("Relevance", "Name A–Z", "Ticker A–Z").forEach { item ->
                            SelectChip(item, sortFilter == item) { sortFilter = item }
                        }
                    }
                    TextButton(onClick = {
                        marketFilter = "All"; typeFilter = "All"; exchangeFilter = "All"; sortFilter = "Relevance"
                    }) { Text("Reset all filters") }
                }
            }
        }
        when (val state = results) {
            Load.Idle -> Text(
                "Search listed companies and ETFs across US and Canadian exchanges.",
                style = MaterialTheme.typography.bodySmall, color = SC.Muted,
            )
            Load.Loading -> LoadingBox("Searching stocks...")
            is Load.Err -> Text(state.message, color = SC.Red, style = MaterialTheme.typography.bodySmall)
            is Load.Ok -> {
                val allRows = state.obj.objs("results")
                val filtered = allRows.filter { stock ->
                    val stockMarket = stock.str("market") ?: "US"
                    val stockType = stock.str("type") ?: "EQUITY"
                    val stockExchange = stock.str("exchange") ?: ""
                    (marketFilter == "All" || (marketFilter == "Canada" && stockMarket == "CA") || stockMarket == marketFilter) &&
                        (typeFilter == "All" || (typeFilter == "Stocks" && stockType == "EQUITY") || (typeFilter == "ETFs" && stockType == "ETF")) &&
                        (exchangeFilter == "All" || stockExchange == exchangeFilter)
                }.let { rows ->
                    when (sortFilter) {
                        "Name A–Z" -> rows.sortedBy { it.str("name")?.lowercase().orEmpty() }
                        "Ticker A–Z" -> rows.sortedBy { it.str("symbol")?.lowercase().orEmpty() }
                        else -> rows
                    }
                }
                Text("${filtered.size} matching results · ${allRows.size} found", style = MaterialTheme.typography.labelSmall, color = SC.Muted)
                if (filtered.isEmpty()) EmptyNote(if (allRows.isEmpty()) "No matching US or Canadian stocks found. Try a shorter company name or ticker." else "No results match these filters. Change a filter or reset them.")
                filtered.take(12).forEach { stock ->
                    ScCard(onClick = {
                        onGo(stock.str("symbol") ?: "", stock.str("market") ?: market)
                        text = ""
                        vm.clearStockSearch()
                    }) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            Column(Modifier.weight(1f)) {
                                Text(stock.str("name") ?: stock.str("symbol") ?: "", style = MaterialTheme.typography.titleSmall, color = SC.Text)
                                Text(stock.str("symbol") ?: "", style = MaterialTheme.typography.bodyMedium, color = SC.Blue)
                            }
                            Column(horizontalAlignment = Alignment.End) {
                                Chip(stock.str("market") ?: "US", SC.Blue)
                                Text(stock.str("exchange") ?: "", style = MaterialTheme.typography.labelSmall, color = SC.Muted)
                                Text(if (stock.str("type") == "ETF") "ETF" else "Stock", style = MaterialTheme.typography.labelSmall, color = SC.Muted)
                            }
                        }
                    }
                }
                Text("Yahoo Finance symbol search · quote timing depends on the exchange.", style = MaterialTheme.typography.labelSmall, color = SC.Muted)
            }
        }
    }
}

@Composable
fun DiscoverScreen(vm: AppViewModel, openStock: (String, String) -> Unit) {
    val market by vm.market.collectAsState()
    val top by vm.discover.collectAsState()
    val low by vm.lowRisk.collectAsState()
    val scans by vm.scans.collectAsState()
    LaunchedEffect(market) { vm.loadDiscover() }
    Page("Discover", vm, showMarket = false, onRefresh = { vm.loadDiscover() }) {
        SymbolSearch(market, vm, onGo = openStock)
        Text(
            "Search by company name, brand or ticker. Choose a result to open its full research report.",
            style = MaterialTheme.typography.bodySmall, color = SC.Muted,
        )

        SectionTitle("Scans")
        ScCard {
            val runs = (scans as? Load.Ok)?.obj?.objs("runs").orEmpty()
            val universes = if (market == "CA") listOf("TSX50" to "TSX liquid leaders starter basket") else listOf("SP500" to "S&P 500 starter basket", "NASDAQ100" to "NASDAQ 100 starter basket")
            universes.forEach { (id, name) ->
                val run = runs.firstOrNull { it.str("universe") == id }
                val isRunning = run?.str("status") == "running"
                Column(Modifier.fillMaxWidth()) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(name, style = MaterialTheme.typography.titleSmall)
                            ScanStatusLine(run, "Status")
                        }
                        OutlinedButton(
                            onClick = { vm.runScan(id) },
                            contentPadding = PaddingValues(horizontal = 12.dp),
                            enabled = !isRunning,
                        ) {
                            Text(if (isRunning) "Running..." else "Run now")
                        }
                    }
                    if (isRunning) {
                        Column(Modifier.fillMaxWidth().padding(top = 8.dp)) {
                            LinearProgressIndicator()
                            Text(
                                "Scanning ${run.num("succeeded")?.toInt() ?: 0}/${run.num("requested")?.toInt() ?: 0} stocks...",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.primary,
                            )
                        }
                    }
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
fun RankedList(state: Load, openStock: (String, String) -> Unit, empty: String, retry: () -> Unit) {
    LoadView(state, retry) { o ->
        val rows = o.objs("results")
        if (rows.isEmpty()) EmptyNote(empty)
        rows.forEach { s -> StockRow(s) { openStock(s.str("symbol") ?: "", s.str("market") ?: "US") } }
        o.str("note")?.let { if (rows.isNotEmpty()) Text(it, style = MaterialTheme.typography.bodySmall, color = SC.Muted) }
    }
}
