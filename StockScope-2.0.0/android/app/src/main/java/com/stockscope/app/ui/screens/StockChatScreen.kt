package com.stockscope.app.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Send
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.stockscope.app.data.*
import com.stockscope.app.ui.*
import com.stockscope.app.ui.theme.SC
import com.stockscope.app.vm.AppViewModel
import com.stockscope.app.vm.Load
import com.stockscope.app.vm.StockChatLine

@Composable
fun StockChatScreen(vm: AppViewModel, symbol: String, market: String, onBack: () -> Unit) {
    val detailState by vm.detail.collectAsState()
    val portfolioState by vm.portfolio.collectAsState()
    val chat by vm.stockChat.collectAsState()
    val quoteState by vm.liveQuote.collectAsState()
    var draft by remember(symbol, market) { mutableStateOf("") }
    val listState = rememberLazyListState()
    val analysis = (detailState as? Load.Ok)?.obj

    LaunchedEffect(symbol, market) {
        vm.prepareStockChat(symbol, market)
        vm.loadQuote(symbol, market)
        if (vm.portfolio.value !is Load.Ok) vm.loadPortfolio()
        if (vm.detail.value !is Load.Ok) vm.loadDetail(symbol, market)
    }
    LaunchedEffect(symbol, market) {
        while (true) { kotlinx.coroutines.delay(60_000); vm.loadQuote(symbol, market) }
    }
    LaunchedEffect(chat.messages.size, chat.loading, chat.error) {
        val count = (if (chat.messages.isEmpty()) 1 else 0) + chat.messages.size + (if (chat.loading) 1 else 0) + (if (chat.error != null) 1 else 0)
        if (count > 0) listState.animateScrollToItem(count - 1)
    }

    val savedPositions = ((portfolioState as? Load.Ok)?.obj?.objs("positions") ?: emptyList()).filter {
        (it.str("symbol") ?: "").equals(symbol, ignoreCase = true) &&
            (it.str("market") ?: "US").equals(market, ignoreCase = true)
    }
    val quantity = savedPositions.sumOf { it.num("quantity") ?: 0.0 }
    val cost = savedPositions.sumOf { (it.num("quantity") ?: 0.0) * (it.num("avg_cost") ?: 0.0) }
    val averageCost = if (quantity > 0) cost / quantity else null
    val currency = savedPositions.firstOrNull()?.str("currency") ?: if (market == "CA") "CAD" else "USD"

    fun submit(text: String = draft) {
        if (text.isBlank() || chat.loading) return
        vm.sendStockChat(symbol, market, text, analysis)
        draft = ""
    }

    Column(Modifier.fillMaxSize().background(SC.Bg).navigationBarsPadding()) {
        Row(
            Modifier.fillMaxWidth().background(SC.Surface).padding(horizontal = 8.dp, vertical = 7.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onBack) { Icon(Icons.Default.ArrowBack, "Back", tint = SC.Text) }
            Column(Modifier.weight(1f)) {
                Text("StockScope AI", style = MaterialTheme.typography.titleLarge)
                Text("${displaySymbol(symbol)} · ${if (market == "CA") "Canada" else "US market"}", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
                (quoteState as? Load.Ok)?.obj?.let { q ->
                    Text("${fmtPrice(q.num("price"), q.str("currency") ?: if (market == "CA") "CAD" else "USD")}  ·  ${q.str("delay_label") ?: "Quote status unavailable"}", style = MaterialTheme.typography.labelSmall, color = SC.Amber)
                }
            }
            Icon(Icons.Default.AutoAwesome, null, tint = SC.Blue, modifier = Modifier.padding(end = 10.dp).size(22.dp))
        }

        Column(Modifier.weight(1f).fillMaxWidth()) {
            when (detailState) {
                Load.Idle, Load.Loading -> LoadingBox("Loading selected stock context…")
                is Load.Err -> Text("Stock analysis could not be loaded. You can still ask general questions about $symbol.", color = SC.Amber, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp))
                else -> {}
            }

            if (quantity > 0 && averageCost != null) {
                ScCard(Modifier.padding(horizontal = 12.dp, vertical = 4.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Your saved position", style = MaterialTheme.typography.labelMedium, color = SC.Blue, modifier = Modifier.weight(1f))
                        Chip("Linked", SC.Green)
                    }
                    Text("${fmtNum(quantity, 4).trimEnd('0').trimEnd('.')} shares · average entry ${fmtPrice(averageCost, currency)}", style = MaterialTheme.typography.bodyMedium)
                    Text("Your saved holding is shown for reference. Include your entry price and quantity in your question for position-specific analysis.", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
                }
            } else if (portfolioState is Load.Ok) {
                Text("No saved $symbol position. Include your entry price and quantity in your question for position-specific analysis.", color = SC.Muted, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(horizontal = 14.dp, vertical = 7.dp))
            }

            LazyColumn(
                state = listState,
                modifier = Modifier.weight(1f).fillMaxWidth(),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(9.dp),
            ) {
                if (chat.messages.isEmpty()) {
                    item {
                        ScCard {
                            Text("Ask anything about $symbol", style = MaterialTheme.typography.titleMedium)
                            Text("StockScope AI uses your recent conversation, the selected stock analysis, and any saved position available on the server. Yahoo Finance quotes may be delayed and are not exchange real-time. AI requests use the server configuration and may be limited by the provider free tier.", style = MaterialTheme.typography.bodyMedium, color = SC.Muted)
                            Text("Try asking", color = SC.Blue, style = MaterialTheme.typography.labelMedium)
                            FlowRowCompat {
                                SuggestionChip("Review my position") {
                                    submit("Review my saved position in $symbol. Explain my current gain or loss, the key downside risks, and what would change the outlook.")
                                }
                                SuggestionChip("Buy more or wait?") {
                                    submit("Based on the current StockScope analysis for $symbol, what evidence supports adding shares versus waiting? Explain both sides and the risks.")
                                }
                                SuggestionChip("Main risks") {
                                    submit("What are the most important risks for $symbol right now, and which ones are reflected in the StockScope analysis?")
                                }
                                SuggestionChip("Explain the score") {
                                    submit("Explain the current StockScope score and verdict for $symbol in simple language. What is strong, weak, or missing?")
                                }
                            }
                        }
                    }
                }
                itemsIndexed(chat.messages) { _, line -> ChatBubble(line) }
                if (chat.loading) {
                    item {
                        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            CircularProgressIndicator(Modifier.size(17.dp), strokeWidth = 2.dp, color = SC.Blue)
                            Text("Thinking about $symbol…", style = MaterialTheme.typography.bodySmall, color = SC.Muted)
                        }
                    }
                }
                if (chat.error != null) {
                    item {
                        ScCard {
                            Text(chat.error ?: "AI request failed", color = SC.Red, style = MaterialTheme.typography.bodySmall)
                            TextButton(onClick = { vm.retryStockChat(symbol, market, analysis) }) {
                                Icon(Icons.Default.Refresh, null, Modifier.size(16.dp)); Spacer(Modifier.width(4.dp)); Text("Retry")
                            }
                        }
                    }
                }
            }
        }

        Row(
            Modifier.fillMaxWidth().background(SC.Surface).imePadding().padding(horizontal = 10.dp, vertical = 8.dp),
            verticalAlignment = Alignment.Bottom,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            OutlinedTextField(
                value = draft,
                onValueChange = { draft = it.take(2400) },
                modifier = Modifier.weight(1f),
                placeholder = { Text("Ask about $symbol…") },
                maxLines = 4,
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences, imeAction = ImeAction.Send),
                keyboardActions = KeyboardActions(onSend = { submit() }),
                shape = RoundedCornerShape(18.dp),
            )
            FilledIconButton(
                onClick = { submit() },
                enabled = draft.isNotBlank() && !chat.loading,
                modifier = Modifier.size(50.dp),
            ) { Icon(Icons.Default.Send, "Send") }
        }
        Text(
            "Educational research only · Not personalized financial advice · AI can make mistakes.",
            Modifier.fillMaxWidth().background(SC.Bg).padding(horizontal = 12.dp, vertical = 4.dp),
            color = SC.Muted, fontSize = 9.sp,
        )
    }
}

@Composable
private fun ChatBubble(line: StockChatLine) {
    val user = line.role == "user"
    Row(Modifier.fillMaxWidth(), horizontalArrangement = if (user) Arrangement.End else Arrangement.Start) {
        Surface(
            modifier = Modifier.fillMaxWidth(0.9f),
            shape = RoundedCornerShape(if (user) 17.dp else 17.dp),
            color = if (user) SC.Blue.copy(alpha = 0.22f) else SC.Surface,
            border = androidx.compose.foundation.BorderStroke(1.dp, if (user) SC.Blue.copy(alpha = 0.35f) else SC.Outline),
        ) {
            Column(Modifier.padding(11.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(if (user) "YOU" else "STOCKSCOPE AI", color = if (user) SC.Blue else SC.Green, style = MaterialTheme.typography.labelSmall, fontWeight = FontWeight.Bold)
                Text(line.content, color = SC.Text, style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
}

@Composable
private fun SuggestionChip(text: String, onClick: () -> Unit) {
    AssistChip(onClick = onClick, label = { Text(text, fontSize = 11.sp) })
}
