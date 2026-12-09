package com.stockscope.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.stockscope.app.data.*
import com.stockscope.app.ui.*
import com.stockscope.app.ui.theme.SC
import com.stockscope.app.vm.AppViewModel
import com.stockscope.app.vm.Load
import com.stockscope.app.vm.ScreenerFilters

private val SORTS = listOf("score" to "Best overall", "technical" to "Technical", "fundamental" to "Fundamental", "risk" to "Lowest risk", "confidence" to "Highest confidence")

@Composable
private fun NumField(label: String, value: String, onChange: (String) -> Unit, modifier: Modifier = Modifier) {
    OutlinedTextField(
        value = value, onValueChange = { onChange(it.filter { c -> c.isDigit() || c == '.' }.take(12)) }, singleLine = true,
        label = { Text(label, maxLines = 1) }, modifier = modifier,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
    )
}

@Composable
fun ScreenerScreen(vm: AppViewModel, openStock: (String, String) -> Unit) {
    val market by vm.market.collectAsState()
    val state by vm.screener.collectAsState()
    val f by vm.filters.collectAsState()
    var showFilters by remember { mutableStateOf(false) }
    var draft by remember(f) { mutableStateOf(f) }
    LaunchedEffect(market) { vm.loadScreener() }
    Page("Screener", vm, showMarket = true, onRefresh = { vm.loadScreener() }) {
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.fillMaxWidth()) {
            SORTS.take(3).forEach { (k, v) -> SelectChip(v, f.sort == k) { vm.updateFilters(f.copy(sort = k)) } }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.fillMaxWidth()) {
            SORTS.drop(3).forEach { (k, v) -> SelectChip(v, f.sort == k) { vm.updateFilters(f.copy(sort = k)) } }
            Spacer(Modifier.weight(1f))
            OutlinedButton(onClick = { showFilters = !showFilters }, contentPadding = PaddingValues(horizontal = 12.dp)) { Text(if (showFilters) "Hide filters" else "Filters") }
        }
        if (showFilters) {
            ScCard {
                val sectors = (state as? Load.Ok)?.obj?.strs("sectors").orEmpty()
                Text("Sector", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
                FlowRowCompat { SelectChip("Any", draft.sector == null) { draft = draft.copy(sector = null) }; sectors.forEach { s -> SelectChip(s, draft.sector == s) { draft = draft.copy(sector = s) } } }
                Text("Verdict", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
                FlowRowCompat { listOf("Strong Buy", "Buy", "Hold", "Avoid").forEach { v -> SelectChip(v, v in draft.verdicts) { draft = draft.copy(verdicts = draft.verdicts.toggle(v)) } } }
                Text("Risk class", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
                FlowRowCompat { listOf("Low", "Medium", "High", "Very High").forEach { v -> SelectChip(v, v in draft.risks) { draft = draft.copy(risks = draft.risks.toggle(v)) } } }
                Text("Market cap", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
                FlowRowCompat { listOf("Mega", "Large", "Mid", "Small").forEach { v -> SelectChip(v, v in draft.capBands) { draft = draft.copy(capBands = draft.capBands.toggle(v)) } } }
                Text("Investment horizon", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
                FlowRowCompat {
                    listOf<String?>(null, "1–3 months", "1–6 months", "6–18 months").forEach { h -> SelectChip(h ?: "Any", draft.horizon == h) { draft = draft.copy(horizon = h) } }
                }
                Text("Minimum composite score: ${draft.minScore.toInt()}", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
                Slider(value = draft.minScore, onValueChange = { draft = draft.copy(minScore = it) }, valueRange = 0f..95f, steps = 18)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    NumField("Max price", draft.maxPrice, { draft = draft.copy(maxPrice = it) }, Modifier.weight(1f))
                    NumField("Budget per share", draft.budget, { draft = draft.copy(budget = it) }, Modifier.weight(1f))
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    NumField("Min volume", draft.minVolume, { draft = draft.copy(minVolume = it) }, Modifier.weight(1f))
                    NumField("Min revenue growth %", draft.minRevenueGrowth, { draft = draft.copy(minRevenueGrowth = it) }, Modifier.weight(1f))
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = { vm.updateFilters(draft); showFilters = false }, Modifier.weight(1f)) { Text("Apply") }
                    OutlinedButton(onClick = { draft = ScreenerFilters(sort = f.sort); vm.updateFilters(draft) }, Modifier.weight(1f)) { Text("Reset") }
                }
                Text("Stocks missing a filtered field are excluded rather than assumed to pass.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
            }
        }
        LoadView(state, { vm.loadScreener() }) { o ->
            Text("${o.num("count")?.toInt() ?: 0} of ${o.num("universe_size")?.toInt() ?: 0} scanned stocks match", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
            val rows = o.objs("results")
            if (rows.isEmpty()) EmptyNote("No matches. Loosen the filters, or run a scan from Discover so there is data to screen.")
            rows.forEachIndexed { i, s ->
                Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("${i + 1}", color = SC.Muted, style = MaterialTheme.typography.labelMedium, modifier = Modifier.width(22.dp))
                    Box(Modifier.weight(1f)) { StockRow(s) { openStock(s.str("symbol") ?: "", s.str("market") ?: market) } }
                }
            }
            o.str("note")?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = SC.Muted) }
        }
    }
}

private fun Set<String>.toggle(v: String): Set<String> = if (v in this) this - v else this + v
