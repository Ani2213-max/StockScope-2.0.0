package com.stockscope.app.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.google.gson.JsonObject
import com.stockscope.app.data.*
import com.stockscope.app.ui.*
import com.stockscope.app.ui.theme.SC
import com.stockscope.app.vm.AppViewModel
import com.stockscope.app.vm.Load

@Composable
fun PortfolioScreen(vm: AppViewModel, openStock: (String, String) -> Unit) {
    val state by vm.portfolio.collectAsState()
    val market by vm.market.collectAsState()
    var showAdd by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { vm.loadPortfolio() }
    if (showAdd) AddPositionDialog(market, onDismiss = { showAdd = false }) { s, m, q, c -> vm.addPosition(s, m, q, c); showAdd = false }
    Page("Portfolio", vm, onRefresh = { vm.loadPortfolio() }, actions = {
        FilledTonalButton(onClick = { showAdd = true }, contentPadding = PaddingValues(horizontal = 12.dp)) { Icon(Icons.Default.Add, null, Modifier.size(16.dp)); Spacer(Modifier.width(4.dp)); Text("Add") }
    }) {
        LoadView(state, { vm.loadPortfolio() }) { o ->
            val totals = o.obj("totals")
            val positions = o.objs("positions")
            if (positions.isEmpty()) EmptyNote("No positions yet. Tap Add to record a purchase: symbol, quantity and your average purchase price.")
            totals?.keySet()?.forEach { cur -> TotalsCard(cur, totals.obj(cur)!!) }
            o.obj("combined")?.let { CombinedTotalsCard(it) }
            if (positions.isNotEmpty()) SectionTitle("Positions")
            positions.forEach { p -> PositionCard(p, onOpen = { openStock(p.str("symbol") ?: "", p.str("market") ?: "US") }, onDelete = { p.num("id")?.let { vm.deletePosition(it.toInt()) } }) }
            o.strs("notes").forEach { Text(it, style = MaterialTheme.typography.bodySmall, color = SC.Muted) }
        }
        SectionTitle("Position size calculator")
        PositionSizer(vm)
    }
}

@Composable
fun CombinedTotalsCard(t: JsonObject) {
    val base = t.str("base_currency") ?: "CAD"
    ScCard {
        Text("All holdings ($base)", style = MaterialTheme.typography.titleSmall)
        KV("Invested (cost basis)", fmtPrice(t.num("invested"), base))
        KV("Market value", fmtPrice(t.num("market_value"), base))
        val pl = t.num("unrealized_pl")
        KV("Unrealized P/L", fmtPrice(pl, base) + "  " + fmtPct(t.num("unrealized_pl_pct")), SC.change(pl))
        val rate = t.num("usd_cad_rate")
        if (rate != null) {
            val asOf = t.str("fx_as_of")?.let { " | as of " + fmtTimestamp(it) } ?: ""
            Text("USD/CAD ${fmtNum(rate, 4)}$asOf", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
        }
    }
}

@Composable
fun TotalsCard(currency: String, t: JsonObject) {
    ScCard {
        Text("Portfolio ($currency)", style = MaterialTheme.typography.titleSmall)
        KV("Invested (cost basis)", fmtPrice(t.num("invested"), currency))
        KV("Market value", fmtPrice(t.num("market_value"), currency))
        val pl = t.num("unrealized_pl")
        KV("Unrealized P/L", fmtPrice(pl, currency) + "  " + fmtPct(t.num("unrealized_pl_pct")), SC.change(pl))
        val sectors = t.objs("sector_exposure")
        if (sectors.isNotEmpty()) {
            Text("Sector concentration", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
            AllocationBar(sectors.map { (it.str("sector") ?: "?") to (it.num("market_value") ?: 0.0) })
            sectors.forEachIndexed { i, s ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(8.dp).background(allocationColor(i), androidx.compose.foundation.shape.CircleShape))
                    Spacer(Modifier.width(6.dp))
                    Text(s.str("sector") ?: "Unknown", style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                    Text(fmtPct(s.num("weight_pct"), 1, false), style = MaterialTheme.typography.bodySmall)
                }
            }
        }
        KV("Diversification score", t.num("diversification_score")?.let { String.format("%.0f / 100", it) } ?: UNAVAILABLE, note = "Based on position count and weight spread")
        t.strs("warnings").forEach { Text("Warning: $it", style = MaterialTheme.typography.bodySmall, color = SC.Amber) }
    }
}

@Composable
fun PositionCard(p: JsonObject, onOpen: () -> Unit, onDelete: () -> Unit) {
    val cur = p.str("currency")
    ScCard(onClick = onOpen) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(displaySymbol(p.str("symbol") ?: ""), fontWeight = FontWeight.Bold, style = MaterialTheme.typography.titleMedium)
                Text("${fmtNum(p.num("quantity"), 4).trimEnd('0').trimEnd('.')} sh @ ${fmtPrice(p.num("avg_cost"), cur)}", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
            }
            Column(horizontalAlignment = Alignment.End) {
                Text(fmtPrice(p.num("market_value"), cur), fontWeight = FontWeight.SemiBold)
                val pl = p.num("unrealized_pl")
                Text(if (pl == null) UNAVAILABLE else fmtPrice(pl, cur) + " (" + fmtPct(p.num("unrealized_pl_pct")) + ")", color = SC.change(pl), style = MaterialTheme.typography.bodySmall)
            }
            IconButton(onClick = onDelete) { Icon(Icons.Default.Delete, "Delete", tint = SC.Muted) }
        }
        KV("Cost basis", fmtPrice(p.num("cost_basis"), cur))
        KV("Allocation", fmtPct(p.num("allocation_pct"), 1, false) + (p.str("sector")?.let { " | $it" } ?: ""))
        QuoteChips(p.obj("quote"))
    }
}

@Composable
fun AddPositionDialog(defaultMarket: String, initialSymbol: String = "", onDismiss: () -> Unit, onAdd: (String, String, Double, Double) -> Unit) {
    var symbol by remember { mutableStateOf(initialSymbol) }
    var qty by remember { mutableStateOf("") }
    var cost by remember { mutableStateOf("") }
    var market by remember { mutableStateOf(defaultMarket) }
    val valid = symbol.isNotBlank() && (qty.toDoubleOrNull() ?: 0.0) > 0 && (cost.toDoubleOrNull() ?: 0.0) > 0
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Add position") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) { SelectChip("US", market == "US") { market = "US" }; SelectChip("Canada", market == "CA") { market = "CA" } }
                OutlinedTextField(symbol, { symbol = it.uppercase().take(20) }, label = { Text("Symbol") }, singleLine = true, keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters))
                OutlinedTextField(qty, { qty = it.filter { c -> c.isDigit() || c == '.' }.take(12) }, label = { Text("Quantity") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
                OutlinedTextField(cost, { cost = it.filter { c -> c.isDigit() || c == '.' }.take(12) }, label = { Text("Average purchase price") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
            }
        },
        confirmButton = { TextButton(enabled = valid, onClick = { onAdd(symbol, market, qty.toDouble(), cost.toDouble()) }) { Text("Add") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

@Composable
fun PositionSizer(vm: AppViewModel, entry0: String = "", stop0: String = "") {
    val res by vm.sizing.collectAsState()
    var capital by remember { mutableStateOf("") }
    var risk by remember { mutableStateOf("1") }
    var entry by remember(entry0) { mutableStateOf(entry0) }
    var stop by remember(stop0) { mutableStateOf(stop0) }
    var maxPos by remember { mutableStateOf("25") }
    fun f(v: String) = v.filter { it.isDigit() || it == '.' }.take(12)
    val kb = KeyboardOptions(keyboardType = KeyboardType.Decimal)
    ScCard {
        Text("How many shares fit your risk limit?", style = MaterialTheme.typography.titleSmall)
        Text(
            "Size = (portfolio value x max risk %) / (entry - stop). The stop is assumed to execute; gaps or fast markets can lose more than planned. " +
                "Risk per trade is capped at 5% and position size is capped, because losses are never unlimited.",
            style = MaterialTheme.typography.bodySmall, color = SC.Muted,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(capital, { capital = f(it) }, label = { Text("Portfolio value") }, singleLine = true, modifier = Modifier.weight(1f), keyboardOptions = kb)
            OutlinedTextField(risk, { risk = f(it) }, label = { Text("Max risk %") }, singleLine = true, modifier = Modifier.weight(1f), keyboardOptions = kb)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(entry, { entry = f(it) }, label = { Text("Entry") }, singleLine = true, modifier = Modifier.weight(1f), keyboardOptions = kb)
            OutlinedTextField(stop, { stop = f(it) }, label = { Text("Stop-loss") }, singleLine = true, modifier = Modifier.weight(1f), keyboardOptions = kb)
        }
        OutlinedTextField(maxPos, { maxPos = f(it) }, label = { Text("Max position % of portfolio") }, singleLine = true, modifier = Modifier.fillMaxWidth(), keyboardOptions = kb)
        val c = capital.toDoubleOrNull(); val r = risk.toDoubleOrNull(); val e = entry.toDoubleOrNull(); val s = stop.toDoubleOrNull(); val mp = maxPos.toDoubleOrNull()
        val inputProblem = when {
            c == null || e == null || s == null || r == null || mp == null -> "Fill every field."
            r <= 0 || r > 5 -> "Max risk must be between 0 and 5 percent."
            mp <= 0 || mp > 100 -> "Max position must be between 0 and 100 percent."
            s >= e -> "Stop-loss must be below the entry price for a long position."
            else -> null
        }
        Button(enabled = inputProblem == null, onClick = { vm.positionSize(c!!, r!!, e!!, s!!, mp!!) }, modifier = Modifier.fillMaxWidth()) { Text("Calculate") }
        if (inputProblem != null && (capital.isNotEmpty() || entry.isNotEmpty())) Text(inputProblem, color = SC.Amber, style = MaterialTheme.typography.bodySmall)
        when (val st = res) {
            is Load.Ok -> st.obj.let { o ->
                KV("Shares", o.num("shares")?.toInt()?.toString() ?: UNAVAILABLE)
                KV("Position value", fmtNum(o.num("position_value")) + "  (" + fmtPct(o.num("position_pct"), 1, false) + ")")
                KV("Max loss if stop executes", fmtNum(o.num("max_loss_at_stop")), SC.Red, note = "Risk budget ${fmtNum(o.num("risk_budget"))}; limited by ${o.str("binding_constraint") ?: "n/a"}")
                o.str("note")?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = SC.Muted) }
            }
            is Load.Err -> Text(st.message, color = SC.Red, style = MaterialTheme.typography.bodySmall)
            Load.Loading -> LoadingBox("Calculating...")
            else -> {}
        }
    }
}
