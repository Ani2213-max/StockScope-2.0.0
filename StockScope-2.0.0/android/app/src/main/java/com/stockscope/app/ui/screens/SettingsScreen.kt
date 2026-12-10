package com.stockscope.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.stockscope.app.BuildConfig
import com.stockscope.app.data.*
import com.stockscope.app.ui.*
import com.stockscope.app.ui.theme.SC
import com.stockscope.app.vm.AppViewModel
import com.stockscope.app.vm.Load

@Composable
fun SettingsScreen(vm: AppViewModel, openPortfolio: () -> Unit) {
    val s = vm.settings
    var url by remember { mutableStateOf(s.baseUrl) }
    var key by remember { mutableStateOf(s.apiKey) }
    var w by remember { mutableStateOf(s.weights) }
    var t by remember { mutableStateOf(s.thresholds) }
    var bg by remember { mutableStateOf(s.backgroundAlerts) }
    val info by vm.backendInfo.collectAsState()
    val cfg by vm.backendConfig.collectAsState()
    LaunchedEffect(Unit) { vm.testConnection() }

    Page("Settings", vm) {
        SectionTitle("Portfolio")
        ScCard {
            Text("Manage your holdings", style = MaterialTheme.typography.titleSmall)
            Text("Review positions, average cost, market value and profit/loss.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
            Button(onClick = openPortfolio, modifier = Modifier.fillMaxWidth()) { Text("Open portfolio and add positions") }
        }
        SectionTitle("Backend connection")
        ScCard {
            OutlinedTextField(url, { url = it.trim() }, label = { Text("Backend URL (https)") }, singleLine = true, modifier = Modifier.fillMaxWidth(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri))
            OutlinedTextField(key, { key = it.trim() }, label = { Text("API key") }, singleLine = true, modifier = Modifier.fillMaxWidth(), visualTransformation = PasswordVisualTransformation(), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password))
            Text("This connection is only for market data, watchlists, and portfolio sync. Offline Stock Assistant chat does not use this server, an AI API key, or a subscription. Leave the API key blank if your data server does not require one.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
            Button(onClick = { vm.saveConnection(url, key) }, modifier = Modifier.fillMaxWidth()) { Text("Save and test connection") }
            when (val st = info) {
                Load.Loading -> LoadingBox("Testing...")
                is Load.Err -> Text(st.message, color = SC.Red, style = MaterialTheme.typography.bodySmall)
                is Load.Ok -> {
                    val o = st.obj
                    Text("Connected: v${o.str("version")} | database ${o.str("database")} (schema ${o.num("schema_version")?.toInt()}) | " + if (o.bool("auth_required") == true) "API key required" else "WARNING: server has no API key set", color = if (o.bool("auth_required") == true) SC.Green else SC.Amber, style = MaterialTheme.typography.bodySmall)
                }
                else -> {}
            }
            (cfg as? Load.Ok)?.obj?.obj("providers")?.let { p ->
                Text("Data providers on the server", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
                p.keySet().forEach { k -> KV(k.replace('_', ' '), p.str(k) ?: UNAVAILABLE) }
            }
            KV("Default URL in this build", BuildConfig.DEFAULT_API_URL)
        }

        SectionTitle("Score weights")
        ScCard {
            val n = w.normalized()
            WeightSlider("Technical", w.technical, n.technical) { w = w.copy(technical = it) }
            WeightSlider("Fundamental", w.fundamental, n.fundamental) { w = w.copy(fundamental = it) }
            WeightSlider("News sentiment", w.sentiment, n.sentiment) { w = w.copy(sentiment = it) }
            WeightSlider("Risk", w.risk, n.risk) { w = w.copy(risk = it) }
            Text("Weights are always rescaled to total 100%. Components with unavailable data are excluded and the rest rescaled, never treated as positive.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
        }
        SectionTitle("Verdict thresholds")
        ScCard {
            val ts = t.sanitized()
            ThresholdSlider("Strong Buy from", t.strongBuy, 50f..100f) { t = t.copy(strongBuy = it) }
            ThresholdSlider("Buy from", t.buy, 30f..99f) { t = t.copy(buy = it) }
            ThresholdSlider("Hold from", t.hold, 5f..95f) { t = t.copy(hold = it) }
            Text("Effective bands: Strong Buy ${ts.strongBuy.toInt()}-100, Buy ${ts.buy.toInt()}-${ts.strongBuy.toInt() - 1}, Hold ${ts.hold.toInt()}-${ts.buy.toInt() - 1}, Avoid 0-${ts.hold.toInt() - 1}.", style = MaterialTheme.typography.bodySmall)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = { vm.saveScoring(w, t); w = s.weights; t = s.thresholds }, modifier = Modifier.weight(1f)) { Text("Save scoring") }
                OutlinedButton(onClick = { w = Weights(); t = Thresholds() }, modifier = Modifier.weight(1f)) { Text("Defaults") }
            }
        }

        SectionTitle("Preferences")
        ScCard {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("Market coverage", Modifier.weight(1f))
                Text("US + Canada (NYSE, NASDAQ, TSX, TSXV, CSE)", color = SC.Muted, style = MaterialTheme.typography.bodySmall)
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Background alert checks")
                    Text("About hourly, local notifications", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
                }
                Switch(checked = bg, onCheckedChange = { bg = it; vm.setBackgroundAlerts(it) })
            }
            KV("AI assistant", "Available on device", note = "Free local analysis assistant; no AI API key or subscription required. Optional Gemini cloud chat depends on server setup.")
            KV("Device ID", s.deviceId, note = "Identifies your watchlist and portfolio on the server (no account needed)")
        }

        SectionTitle("About")
        ScCard {
            Text("StockScope ${BuildConfig.VERSION_NAME}", style = MaterialTheme.typography.titleSmall)
            Text("Educational research tool. Yahoo Finance data is typically delayed about 15 minutes and is not guaranteed exchange real-time data. A high score is not a probability of profit. The app never places trades.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
        }
    }
}

@Composable
private fun WeightSlider(label: String, raw: Double, normalized: Double, onChange: (Double) -> Unit) {
    Column {
        Row { Text(label, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium); Text(String.format("%.0f%%", normalized), style = MaterialTheme.typography.bodyMedium) }
        Slider(value = raw.toFloat(), onValueChange = { onChange(it.toDouble()) }, valueRange = 0f..100f)
    }
}

@Composable
private fun ThresholdSlider(label: String, value: Double, range: ClosedFloatingPointRange<Float>, onChange: (Double) -> Unit) {
    Column {
        Row { Text(label, Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium); Text(String.format("%.0f", value), style = MaterialTheme.typography.bodyMedium) }
        Slider(value = value.toFloat().coerceIn(range), onValueChange = { onChange(it.toDouble().let { d -> Math.round(d).toDouble() }) }, valueRange = range)
    }
}
