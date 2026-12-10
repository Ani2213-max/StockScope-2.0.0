package com.stockscope.app.ui

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.google.gson.JsonObject
import com.stockscope.app.data.*
import com.stockscope.app.ui.theme.SC

@Composable
fun ScCard(modifier: Modifier = Modifier, onClick: (() -> Unit)? = null, content: @Composable ColumnScope.() -> Unit) {
    val m = modifier.fillMaxWidth()
    val shape = RoundedCornerShape(12.dp)
    val colors = CardDefaults.cardColors(containerColor = SC.Surface)
    val border = BorderStroke(1.dp, SC.Outline)
    if (onClick != null) {
        val interaction = remember { MutableInteractionSource() }
        val pressed by interaction.collectIsPressedAsState()
        val scale by animateFloatAsState(if (pressed) 0.985f else 1f, tween(90), label = "cardPress")
        val pressModifier = modifier.fillMaxWidth().graphicsLayer { scaleX = scale; scaleY = scale }
        Card(onClick = onClick, modifier = pressModifier, shape = shape, colors = colors, border = border, interactionSource = interaction) {
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp), content = content)
        }
    } else {
        Card(modifier = m, shape = shape, colors = colors, border = border) {
            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp), content = content)
        }
    }
}

@Composable
fun SectionTitle(text: String, modifier: Modifier = Modifier, trailing: @Composable (() -> Unit)? = null) {
    Row(modifier.fillMaxWidth().padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(text.uppercase(), style = MaterialTheme.typography.labelMedium, color = SC.Muted, letterSpacing = 0.8.sp, modifier = Modifier.weight(1f))
        trailing?.invoke()
    }
}

@Composable
fun Chip(text: String, color: Color = SC.Neutral, filled: Boolean = false, modifier: Modifier = Modifier) {
    Box(
        modifier.clip(RoundedCornerShape(6.dp))
            .background(if (filled) color else color.copy(alpha = 0.14f))
            .padding(horizontal = 7.dp, vertical = 3.dp),
    ) {
        Text(text, color = if (filled) Color.White else color, style = MaterialTheme.typography.labelSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@Composable
fun VerdictChip(verdict: String?) = Chip(verdict ?: "No signal", SC.verdict(verdict), filled = verdict != null)

@Composable
fun RiskChip(risk: String?) = Chip((risk ?: "Risk n/a") + (if (risk != null) " risk" else ""), SC.risk(risk))

@Composable
fun SelectChip(text: String, selected: Boolean, onClick: () -> Unit) {
    FilterChip(
        selected = selected, onClick = onClick,
        label = { Text(text, style = MaterialTheme.typography.labelMedium, maxLines = 1) },
        colors = FilterChipDefaults.filterChipColors(
            selectedContainerColor = SC.Blue.copy(alpha = 0.25f), selectedLabelColor = SC.Text,
            containerColor = SC.Surface, labelColor = SC.Muted,
        ),
        border = FilterChipDefaults.filterChipBorder(enabled = true, selected = selected, borderColor = SC.Outline, selectedBorderColor = SC.Blue),
    )
}

/** Timestamp, session, provider and delayed/stale/real-time status for any quote. Delayed data is never labelled live. */
@Composable
fun QuoteChips(q: JsonObject?, modifier: Modifier = Modifier) {
    if (q == null) {
        Chip("Quote unavailable", SC.Red, modifier = modifier)
        return
    }
    val status = q.str("data_status")
    val statusColor = when (status) { "stale" -> SC.Red; "delayed", "last_close" -> SC.Amber; "realtime", "real-time" -> SC.Green; else -> SC.Neutral }
    var open by remember { mutableStateOf(false) }
    Column(modifier) {
        FlowRowCompat(Modifier.clickable { open = !open }) {
            Chip(dataStatusLabel(status), statusColor)
            Chip(q.str("market_session")?.let { "Market $it" } ?: "Session unknown", SC.Neutral)
            Chip("As of " + fmtTimestamp(q.str("as_of_utc")), SC.Neutral)
            Chip(q.str("provider") ?: "Provider unknown", SC.Neutral)
        }
        AnimatedVisibility(visible = open) {
            Text(q.str("delay_label") ?: "Data may be delayed or incomplete.", style = MaterialTheme.typography.bodySmall, color = SC.Muted, modifier = Modifier.padding(top = 4.dp))
        }
    }
}

@Composable
fun FlowRowCompat(modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    @OptIn(ExperimentalLayoutApi::class)
    FlowRow(modifier, horizontalArrangement = Arrangement.spacedBy(5.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) { content() }
}

@Composable
fun KV(label: String, value: String, valueColor: Color = SC.Text, note: String? = null) {
    Row(Modifier.fillMaxWidth().padding(vertical = 2.dp), verticalAlignment = Alignment.Top) {
        Column(Modifier.weight(1f)) {
            Text(label, style = MaterialTheme.typography.bodyMedium, color = SC.Muted)
            if (note != null) Text(note, style = MaterialTheme.typography.bodySmall, color = SC.Muted.copy(alpha = 0.8f))
        }
        val unavailable = value == UNAVAILABLE
        Text(
            value, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium,
            color = if (unavailable) SC.Muted.copy(alpha = 0.7f) else valueColor,
            fontStyle = if (unavailable) androidx.compose.ui.text.font.FontStyle.Italic else null,
        )
    }
}

@Composable
fun ChangeText(change: Double?, pct: Double?, currency: String? = null, style: androidx.compose.ui.text.TextStyle = MaterialTheme.typography.bodyMedium) {
    val color = SC.change(pct ?: change)
    val txt = when {
        pct == null && change == null -> UNAVAILABLE
        change == null -> fmtPct(pct)
        pct == null -> String.format("%+.2f", change)
        else -> String.format("%+.2f (%s)", change, fmtPct(pct))
    }
    Text(txt, color = color, style = style, fontWeight = FontWeight.Medium)
}

@Composable
fun ScoreBadge(score: Double?, verdict: String?, size: Int = 46, animate: Boolean = false) {
    val c = SC.verdict(verdict)
    // Count-up is opt-in: list rows stay static so scrolling remains inexpensive.
    val shown = if (animate) {
        val value = remember { Animatable(0f) }
        LaunchedEffect(score) { value.animateTo(score?.toFloat() ?: 0f, tween(650, easing = FastOutSlowInEasing)) }
        value.value
    } else score?.toFloat() ?: 0f
    Box(
        Modifier.size(size.dp).clip(RoundedCornerShape(10.dp)).background(c.copy(alpha = 0.18f)),
        contentAlignment = Alignment.Center,
    ) {
        Text(score?.let { String.format("%.0f", shown) } ?: "-", color = c, fontWeight = FontWeight.Bold, fontSize = (size * 0.38).sp)
    }
}

@Composable
fun LoadingBox(text: String = "Loading...") {
    Row(Modifier.fillMaxWidth().padding(24.dp), horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
        CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp, color = SC.Blue)
        Spacer(Modifier.width(10.dp))
        Text(text, color = SC.Muted, style = MaterialTheme.typography.bodyMedium)
    }
}

@Composable
fun ErrorBox(message: String, onRetry: (() -> Unit)? = null) {
    ScCard {
        Text("Something went wrong", color = SC.Red, style = MaterialTheme.typography.titleSmall)
        Text(message, color = SC.Text, style = MaterialTheme.typography.bodyMedium)
        if (onRetry != null) OutlinedButton(onClick = onRetry) { Text("Retry") }
    }
}

@Composable
fun OfflineBanner(fromCache: Boolean, cachedAt: Long?) {
    if (!fromCache) return
    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp)).background(SC.Amber.copy(alpha = 0.15f)).padding(8.dp)) {
        Text(
            "Offline: showing the last saved data" + (cachedAt?.let { " from " + fmtEpoch(it / 1000.0) } ?: "") + ". Prices may be out of date.",
            color = SC.Amber, style = MaterialTheme.typography.bodySmall,
        )
    }
}

@Composable
fun Collapsible(title: String, initiallyOpen: Boolean = false, content: @Composable ColumnScope.() -> Unit) {
    var open by remember { mutableStateOf(initiallyOpen) }
    ScCard {
        Row(Modifier.fillMaxWidth().clickable { open = !open }, verticalAlignment = Alignment.CenterVertically) {
            Text(title, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
            Icon(if (open) Icons.Default.ExpandLess else Icons.Default.ExpandMore, null, tint = SC.Muted)
        }
        AnimatedVisibility(visible = open) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp), content = content)
        }
    }
}

@Composable
fun Disclaimer(modifier: Modifier = Modifier) {
    Text(
        DISCLAIMER, style = MaterialTheme.typography.labelSmall, color = SC.Muted, lineHeight = 12.sp,
        modifier = modifier.fillMaxWidth().background(Color(0xFF0D1730)).padding(horizontal = 10.dp, vertical = 5.dp),
    )
}

@Composable
fun MiniBar(value: Double?, color: Color, modifier: Modifier = Modifier) {
    val fraction = remember { Animatable(0f) }
    LaunchedEffect(value) {
        fraction.animateTo(((value ?: 0.0) / 100.0).coerceIn(0.0, 1.0).toFloat(), tween(550, easing = FastOutSlowInEasing))
    }
    Box(modifier.height(6.dp).clip(RoundedCornerShape(3.dp)).background(SC.Outline)) {
        if (value != null) Box(Modifier.fillMaxHeight().fillMaxWidth(fraction.value).background(color))
    }
}

/** One screener/opportunity row used on Home, Discover and Screener. */
@Composable
fun StockRow(s: JsonObject, onClick: () -> Unit) {
    ScCard(onClick = onClick) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            ScoreBadge(s.num("score"), s.str("verdict"))
            Column(Modifier.weight(1f)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(displaySymbol(s.str("symbol") ?: "?"), fontWeight = FontWeight.Bold, style = MaterialTheme.typography.titleMedium)
                    VerdictChip(s.str("verdict"))
                }
                Text(s.str("name") ?: "", style = MaterialTheme.typography.bodySmall, color = SC.Muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Row(horizontalArrangement = Arrangement.spacedBy(5.dp), modifier = Modifier.padding(top = 3.dp)) {
                    RiskChip(s.str("risk_level"))
                    Chip("Conf. " + (s.num("confidence")?.let { String.format("%.0f%%", it) } ?: UNAVAILABLE), SC.Neutral)
                }
            }
            Column(horizontalAlignment = Alignment.End) {
                Text(fmtPrice(s.num("price"), s.str("currency")), fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodyLarge)
                ChangeText(null, s.num("change_pct"))
                Text(dataStatusLabel(s.str("data_status")), style = MaterialTheme.typography.labelSmall, color = SC.Amber)
            }
        }
    }
}
