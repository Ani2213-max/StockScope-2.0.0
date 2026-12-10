package com.stockscope.app.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.FilterList
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.ChevronRight
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.stockscope.app.ui.*
import com.stockscope.app.ui.theme.SC

@Composable
fun MoreScreen(onScreener: () -> Unit, onAlerts: () -> Unit, onSettings: () -> Unit) {
    Page("More") {
        Text("Tools and preferences", style = MaterialTheme.typography.bodyMedium, color = SC.Muted)
        MoreItem("Screener", "Filter and rank stocks by score, risk, price, and fundamentals.", Icons.Default.FilterList, onScreener)
        MoreItem("Alerts", "Manage price, signal, and news alerts.", Icons.Default.Notifications, onAlerts)
        MoreItem("Settings", "Connection, market preferences, scoring, and notifications.", Icons.Default.Settings, onSettings)
        ScCard {
            Text("StockScope 3.0.0", style = MaterialTheme.typography.titleSmall)
            Text("Evidence-backed research tools. Prices may be delayed; AI answers can be wrong. Always verify important information.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
        }
    }
}

@Composable
private fun MoreItem(title: String, subtitle: String, icon: androidx.compose.ui.graphics.vector.ImageVector, onClick: () -> Unit) {
    ScCard(onClick = onClick) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Icon(icon, null, tint = SC.Blue, modifier = Modifier.size(23.dp))
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.titleSmall)
                Text(subtitle, style = MaterialTheme.typography.bodySmall, color = SC.Muted)
            }
            Icon(Icons.Default.ChevronRight, null, tint = SC.Muted)
        }
    }
}
