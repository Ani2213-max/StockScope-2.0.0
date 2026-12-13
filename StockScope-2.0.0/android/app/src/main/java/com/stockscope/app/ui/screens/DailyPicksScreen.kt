package com.stockscope.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.stockscope.app.data.*
import com.stockscope.app.ui.*
import com.stockscope.app.ui.theme.SC
import com.stockscope.app.vm.AppViewModel
import com.stockscope.app.vm.Load

@Composable
fun DailyPicksScreen(vm: AppViewModel, openStock: (String, String) -> Unit) {
    val market by vm.market.collectAsState()
    val state by vm.dailyPicks.collectAsState()

    LaunchedEffect(market) {
        vm.loadDailyPicks()
        while (true) {
            kotlinx.coroutines.delay(15 * 60 * 1000L)
            vm.loadDailyPicks()
        }
    }

    Page("Daily Picks", vm, showMarket = true, onRefresh = { vm.loadDailyPicks() }) {
        Text(
            "A fresh, evidence-ranked shortlist for the selected market. Updated after the daily market scan.",
            style = MaterialTheme.typography.bodySmall, color = SC.Muted,
        )
        when (val current = state) {
            Load.Idle -> LoadingBox("Loading today's candidates...")
            Load.Loading -> LoadingBox("Refreshing daily candidates...")
            is Load.Err -> {
                Text(current.message, color = SC.Red)
                OutlinedButton(onClick = { vm.loadDailyPicks() }) { Text("Retry") }
            }
            is Load.Ok -> {
                val data = current.obj
                val status = data.str("status") ?: "unavailable"
                val scans = data.objs("scans")
                ScCard {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(if (market == "CA") "Canada · CAD" else "United States · USD", style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
                        Chip(if (status == "fresh") "Today's scan" else "Awaiting refresh", if (status == "fresh") SC.Green else SC.Amber)
                    }
                    KV("Scan completed", data.str("last_scan_utc") ?: UNAVAILABLE)
                    KV("Next scheduled refresh", data.str("next_refresh_utc") ?: "Daily · 12:00 UTC")
                    Text(
                        if (status == "fresh") "Only candidates backed by the latest daily scan are listed below."
                        else "Today's scan is not complete yet. Yesterday's candidates are not being presented as today's buys.",
                        style = MaterialTheme.typography.bodySmall, color = if (status == "fresh") SC.Green else SC.Amber,
                    )
                    OutlinedButton(onClick = { vm.loadDailyPicks() }, modifier = Modifier.fillMaxWidth()) { Text("Refresh now") }
                }

                SectionTitle("Today's buy candidates")
                val picks = data.objs("picks")
                if (picks.isEmpty()) {
                    EmptyNote(if (status != "fresh") "Fresh daily data is not ready. Check again after the scheduled scan." else "No stocks currently meet the Buy criteria. No recommendation is better than forcing a trade.")
                } else {
                    picks.forEachIndexed { index, stock ->
                        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text("#${index + 1}", style = MaterialTheme.typography.labelMedium, color = SC.Muted)
                                Spacer(Modifier.width(6.dp))
                                Chip(stock.str("change") ?: "PICK", if (stock.str("change") == "NEW") SC.Green else SC.Blue)
                            }
                            StockRow(stock) { openStock(stock.str("symbol") ?: "", stock.str("market") ?: market) }
                        }
                    }
                }

                val watch = data.objs("watch")
                if (watch.isNotEmpty()) {
                    SectionTitle("Watch — not buy signals")
                    watch.take(6).forEach { stock ->
                        StockRow(stock) { openStock(stock.str("symbol") ?: "", stock.str("market") ?: market) }
                    }
                }

                val removed = data.objs("removed")
                if (removed.isNotEmpty()) {
                    SectionTitle("No longer on today's list")
                    removed.take(8).forEach { stock ->
                        ScCard {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Column(Modifier.weight(1f)) {
                                    Text(stock.str("name") ?: stock.str("symbol") ?: "", style = MaterialTheme.typography.titleSmall)
                                    Text(stock.str("symbol") ?: "", color = SC.Muted, style = MaterialTheme.typography.bodySmall)
                                }
                                Chip("REMOVED", SC.Neutral)
                            }
                            Text("This stock was on the previous daily list but no longer meets today's Buy criteria.", color = SC.Muted, style = MaterialTheme.typography.bodySmall)
                        }
                    }
                }
                SectionTitle("Scan coverage")
                scans.forEach { scan ->
                    KV(scan.str("universe") ?: "Market scan", "${scan.str("status") ?: "unknown"} · ${scan.num("succeeded")?.toInt() ?: 0} analysed")
                }
                Text("Scores and signals are research filters, not guaranteed outcomes. Confirm the latest quote, spread, liquidity and risk before trading.", color = SC.Muted, style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}
