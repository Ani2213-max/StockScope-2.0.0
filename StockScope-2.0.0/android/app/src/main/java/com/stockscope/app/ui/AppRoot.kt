package com.stockscope.app.ui

import android.net.Uri
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.NavType
import androidx.navigation.compose.*
import androidx.navigation.navArgument
import com.stockscope.app.ui.screens.*
import com.stockscope.app.ui.theme.SC
import com.stockscope.app.vm.AppViewModel

private data class Dest(val route: String, val label: String, val icon: ImageVector)

private val DESTS = listOf(
    Dest("home", "Markets", Icons.Default.Public),
    Dest("daily-picks", "Daily Picks", Icons.Default.AutoAwesome),
    Dest("watchlist", "Watchlist", Icons.Default.Star),
    Dest("charts", "Charts", Icons.Default.ShowChart),
    Dest("alerts", "Alerts", Icons.Default.Notifications),
    Dest("screener", "Screener", Icons.Default.Tune),
    Dest("settings", "Settings", Icons.Default.Settings),
)

@Composable
fun AppRoot(vm: AppViewModel) {
    val nav = rememberNavController()
    val snack = remember { SnackbarHostState() }
    LaunchedEffect(Unit) { vm.messages.collect { snack.showSnackbar(it) } }
    val backStack by nav.currentBackStackEntryAsState()
    val route = backStack?.destination?.route
    val openStock: (String, String) -> Unit = { sym, market ->
        if (sym.isNotBlank()) {
            val selectedMarket = if (market.equals("CA", true)) "CA" else "US"
            nav.navigate("detail/$selectedMarket/${Uri.encode(sym)}")
        }
    }

    Scaffold(
        containerColor = SC.Bg,
        snackbarHost = { SnackbarHost(snack) },
        bottomBar = {
            val immersive = route?.startsWith("detail/") == true || route?.startsWith("stock-chat/") == true
            if (!immersive) {
                Column(Modifier.navigationBarsPadding()) {
                    Disclaimer()
                    Row(Modifier.fillMaxWidth().background(SC.Surface).height(62.dp)) {
                        DESTS.forEach { d ->
                            val selected = route == d.route
                            Column(
                                Modifier.weight(1f).fillMaxHeight().clickable {
                                    nav.navigate(d.route) {
                                        popUpTo(nav.graph.findStartDestination().id) { saveState = true }
                                        launchSingleTop = true
                                        restoreState = true
                                    }
                                },
                                horizontalAlignment = Alignment.CenterHorizontally,
                                verticalArrangement = Arrangement.Center,
                            ) {
                                Icon(d.icon, d.label, tint = if (selected) SC.Blue else SC.Muted, modifier = Modifier.size(20.dp))
                                Text(d.label, fontSize = 9.sp, maxLines = 1, softWrap = false, overflow = TextOverflow.Clip, color = if (selected) SC.Blue else SC.Muted)
                            }
                        }
                    }
                }
            }
        },
    ) { pad ->
        NavHost(nav, startDestination = "home", modifier = Modifier.padding(pad).statusBarsPadding()) {
            composable("home") { HomeScreen(vm, openStock) { nav.navigate("discover") } }
            composable("daily-picks") { DailyPicksScreen(vm, openStock) }
            composable("discover") { DiscoverScreen(vm, openStock) }
            composable("charts") { ChartsHubScreen(vm, openStock) }
            composable("screener") { ScreenerScreen(vm, openStock) }
            composable("portfolio") { PortfolioScreen(vm, openStock) }
            composable("watchlist") { WatchlistScreen(vm, openStock) }
            composable("alerts") { AlertsScreen(vm) }
            composable("settings") { SettingsScreen(vm) { nav.navigate("portfolio") } }
            composable("more") {
                MoreScreen(
                    onScreener = { nav.navigate("screener") },
                    onAlerts = { nav.navigate("alerts") },
                    onSettings = { nav.navigate("settings") },
                )
            }
            composable("detail/{market}/{symbol}", arguments = listOf(navArgument("market") { type = NavType.StringType }, navArgument("symbol") { type = NavType.StringType })) { e ->
                val symbol = Uri.decode(e.arguments?.getString("symbol") ?: "")
                val market = e.arguments?.getString("market") ?: "US"
                DetailScreen(vm, symbol, market, onBack = { nav.popBackStack() }, onOpenChat = {
                    nav.navigate("stock-chat/$market/${Uri.encode(symbol)}")
                })
            }
            composable("stock-chat/{market}/{symbol}", arguments = listOf(navArgument("market") { type = NavType.StringType }, navArgument("symbol") { type = NavType.StringType })) { e ->
                val market = e.arguments?.getString("market") ?: "US"
                StockChatScreen(vm, Uri.decode(e.arguments?.getString("symbol") ?: ""), market, onBack = { nav.popBackStack() })
            }
        }
    }
}

