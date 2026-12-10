package com.stockscope.app.ui.screens

import android.Manifest
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.stockscope.app.data.*
import com.stockscope.app.ui.*
import com.stockscope.app.ui.theme.SC
import com.stockscope.app.vm.AppViewModel

val ALERT_KINDS = listOf(
    "verdict" to "Verdict reached (Strong Buy / Buy)",
    "price_above" to "Price target reached (above)",
    "price_below" to "Stop-loss hit (price below)",
    "rsi_below" to "RSI below (oversold)",
    "rsi_above" to "RSI above (overbought)",
    "macd_cross_up" to "MACD crosses above signal (bullish clue)",
    "macd_cross_down" to "MACD crosses below signal (bearish clue)",
    "golden_cross" to "SMA 50 crosses above SMA 200 (golden cross)",
    "death_cross" to "SMA 50 crosses below SMA 200 (death cross)",
    "breakout_up" to "Price breaks above prior 20-bar high",
    "breakout_down" to "Price breaks below prior 20-bar low",
    "bb_squeeze" to "Bollinger Band squeeze detected",
    "supertrend_bull" to "Supertrend turns bullish",
    "unusual_volume" to "Unusual volume",
    "news" to "Major news event",
    "earnings" to "Earnings date approaching",
)

@Composable
fun AlertsScreen(vm: AppViewModel) {
    val state by vm.alerts.collectAsState()
    val notes by vm.notifications.collectAsState()
    val market by vm.market.collectAsState()
    LaunchedEffect(Unit) { vm.loadAlerts() }
    var symbol by remember { mutableStateOf("") }
    var kind by remember { mutableStateOf("verdict") }
    var threshold by remember { mutableStateOf("") }
    var verdict by remember { mutableStateOf("Buy") }
    var menu by remember { mutableStateOf(false) }
    val needsThreshold = kind in setOf("price_above", "price_below", "rsi_above", "rsi_below")
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }

    Page("Alerts", vm, showMarket = true, onRefresh = { vm.loadAlerts() }) {
        ScCard {
            Text("New alert", style = MaterialTheme.typography.titleSmall)
            OutlinedTextField(symbol, { symbol = it.uppercase().take(20) }, label = { Text("Symbol") }, singleLine = true, modifier = Modifier.fillMaxWidth(), keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters))
            Box {
                OutlinedButton(onClick = { menu = true }, modifier = Modifier.fillMaxWidth()) { Text(ALERT_KINDS.first { it.first == kind }.second, maxLines = 1) }
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    ALERT_KINDS.forEach { (k, label) -> DropdownMenuItem(text = { Text(label) }, onClick = { kind = k; menu = false }) }
                }
            }
            if (needsThreshold) OutlinedTextField(threshold, { threshold = it.filter { c -> c.isDigit() || c == '.' }.take(12) }, label = { Text(if (kind.startsWith("rsi")) "RSI level (0-100)" else "Price") }, singleLine = true, modifier = Modifier.fillMaxWidth(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
            if (kind == "verdict") Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) { SelectChip("Buy or better", verdict == "Buy") { verdict = "Buy" }; SelectChip("Strong Buy only", verdict == "Strong Buy") { verdict = "Strong Buy" } }
            val th = threshold.toDoubleOrNull()
            val ok = symbol.isNotBlank() && (!needsThreshold || th != null)
            Button(enabled = ok, onClick = { vm.createAlert(symbol, market, kind, if (needsThreshold) th else null, if (kind == "verdict") verdict else null); symbol = ""; threshold = "" }, modifier = Modifier.fillMaxWidth()) { Text("Create ${if (market == "CA") "Canada" else "US"} market alert") }
        }

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { vm.checkAlertsNow() }, modifier = Modifier.weight(1f)) { Text("Check now") }
            if (Build.VERSION.SDK_INT >= 33) OutlinedButton(onClick = { permission.launch(Manifest.permission.POST_NOTIFICATIONS) }, modifier = Modifier.weight(1f)) { Text("Allow notifications") }
        }
        Text("The app checks your alerts about once an hour in the background while Alerts in Settings is on. Alerts are research signals, not instructions to trade.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)

        SectionTitle("Your alerts")
        LoadView(state, { vm.loadAlerts() }) { o ->
            val items = o.objs("items")
            if (items.isEmpty()) EmptyNote("No alerts yet.")
            items.forEach { a ->
                ScCard {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(displaySymbol(a.str("symbol") ?: "") + "  " + (a.str("market") ?: ""), fontWeight = FontWeight.Bold)
                            val k = a.str("kind") ?: ""
                            Text((ALERT_KINDS.firstOrNull { it.first == k }?.second ?: k) + (a.num("threshold")?.let { " | " + fmtNum(it) } ?: ""), style = MaterialTheme.typography.bodySmall, color = SC.Muted)
                            Text("Last triggered: " + fmtEpoch(a.num("last_triggered")), style = MaterialTheme.typography.bodySmall, color = SC.Muted)
                        }
                        IconButton(onClick = { a.num("id")?.let { vm.deleteAlert(it.toInt()) } }) { Icon(Icons.Default.Delete, "Delete", tint = SC.Muted) }
                    }
                }
            }
        }

        SectionTitle("Recent notifications")
        LoadView(notes, { vm.loadAlerts() }) { o ->
            val items = o.objs("items")
            if (items.isEmpty()) EmptyNote("Nothing has triggered yet.")
            items.take(25).forEach { n ->
                ScCard {
                    Text(n.str("title") ?: "Alert", fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodyMedium)
                    Text(n.str("body") ?: "", style = MaterialTheme.typography.bodySmall)
                    Text(fmtEpoch(n.num("created_at")), style = MaterialTheme.typography.labelSmall, color = SC.Muted)
                }
            }
        }
    }
}
