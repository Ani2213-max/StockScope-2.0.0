package com.stockscope.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.google.gson.JsonObject
import com.stockscope.app.data.*
import com.stockscope.app.ui.*
import com.stockscope.app.ui.theme.SC
import com.stockscope.app.vm.AppViewModel
import com.stockscope.app.vm.Load

@Composable
fun Page(
    title: String, vm: AppViewModel? = null, showMarket: Boolean = false, onRefresh: (() -> Unit)? = null,
    actions: @Composable RowScope.() -> Unit = {}, scroll: Boolean = true, content: @Composable ColumnScope.() -> Unit,
) {
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(start = 14.dp, end = 6.dp, top = 8.dp, bottom = 2.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(title, style = MaterialTheme.typography.headlineSmall, modifier = Modifier.weight(1f))
            if (showMarket && vm != null) {
                val m by vm.market.collectAsState()
                Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                    SelectChip("US", m == "US") { vm.setMarket("US") }
                    SelectChip("Canada", m == "CA") { vm.setMarket("CA") }
                }
            }
            actions()
            if (onRefresh != null) IconButton(onClick = onRefresh) { Icon(Icons.Default.Refresh, "Refresh", tint = SC.Muted) }
        }
        val body: @Composable ColumnScope.() -> Unit = {
            Column(Modifier.padding(horizontal = 12.dp, vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) { content() }
        }
        if (scroll) Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) { body(); Spacer(Modifier.height(12.dp)) }
        else Column(Modifier.fillMaxSize()) { body() }
    }
}

/** Renders loading / error / content for a Load state; offline cache is flagged with a banner. */
@Composable
fun LoadView(state: Load, onRetry: () -> Unit, content: @Composable (JsonObject) -> Unit) {
    when (state) {
        Load.Idle, Load.Loading -> LoadingBox()
        is Load.Err -> ErrorBox(state.message, onRetry)
        is Load.Ok -> {
            OfflineBanner(state.result.fromCache, state.result.cachedAtMillis)
            content(state.obj)
        }
    }
}

@Composable
fun EmptyNote(text: String) {
    ScCard { Text(text, style = MaterialTheme.typography.bodyMedium, color = SC.Muted) }
}

@Composable
fun ScanStatusLine(run: JsonObject?, label: String) {
    if (run == null) {
        Text("$label: never run on this server yet", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
        return
    }
    val ok = run.num("succeeded")?.toInt() ?: 0
    val req = run.num("requested")?.toInt() ?: 0
    val complete = run.bool("complete") == true
    val status = run.str("status") ?: ""
    val color = when { status == "running" -> SC.Blue; complete -> SC.Green; else -> SC.Amber }
    Text(
        "$label: " + (if (status == "running") "running now" else "last ran ${fmtEpoch(run.num("finished_at"))}") +
            " | $ok of $req stocks scanned" + (if (status != "running") (if (complete) " | complete" else " | INCOMPLETE data") else ""),
        style = MaterialTheme.typography.bodySmall, color = color,
    )
}
