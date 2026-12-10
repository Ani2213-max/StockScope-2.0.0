package com.stockscope.app.ui

import android.net.Uri
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.animateColorAsState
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
    Dest("home", "Home", Icons.Default.Home),
    Dest("discover", "Discover", Icons.Default.Explore),
    Dest("portfolio", "Portfolio", Icons.Default.PieChart),
    Dest("watchlist", "Watchlist", Icons.Default.Star),
    Dest("more", "More", Icons.Default.MoreHoriz),
)

@Composable
fun AppRoot(vm: AppViewModel) {
    val nav = rememberNavController()
    val snack = remember { SnackbarHostState() }
    LaunchedEffect(Unit) { vm.messages.collect { snack.showSnackbar(it) } }
    val backStack by nav.currentBackStackEntryAsState()
    val route = backStack?.destination?.route
    val openStock: (String, String) -> Unit = { sym, m -> if (sym.isNotBlank()) nav.navigate("detail/$m/${Uri.encode(sym)}") }

    Scaffold(
        containerColor = SC.Bg,
        snackbarHost = { SnackbarHost(snack) },
        bottomBar = {
            val immersive = route?.startsWith("detail/") == true || route?.startsWith("stock-chat/") == true
            if (!immersive) {
                Column(Modifier.navigationBarsPadding()) {
                    Disclaimer()
                    Row(Modifier.fillMaxWidth().background(Color0F1A33).height(58.dp)) {
                        DESTS.forEach { d ->
                            val selected = route == d.route || (d.route == "more" && (route == "screener" || route == "alerts" || route == "settings"))
                            val tint by animateColorAsState(if (selected) SC.Blue else SC.Muted, tween(180), label = "tabTint")
                            Column(
                                Modifier.weight(1f).fillMaxHeight().clickable {
                                    nav.navigate(d.route) { popUpTo(nav.graph.findStartDestination().id) { saveState = true }; launchSingleTop = true; restoreState = true }
                                },
                                horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center,
                            ) {
                                Icon(d.icon, d.label, tint = tint, modifier = Modifier.size(21.dp))
                                Text(d.label, fontSize = 10.sp, maxLines = 1, softWrap = false, overflow = TextOverflow.Clip, color = tint)
                            }
                        }
                    }
                }
            }
        },
    ) { pad ->
        NavHost(
            nav, startDestination = "home", modifier = Modifier.padding(pad).statusBarsPadding(),
            enterTransition = { fadeIn(tween(220)) },
            exitTransition = { fadeOut(tween(140)) },
            popEnterTransition = { fadeIn(tween(220)) },
            popExitTransition = { fadeOut(tween(140)) },
        ) {
            composable("home") { HomeScreen(vm, openStock) }
            composable("discover") { DiscoverScreen(vm, openStock) }
            composable("screener") { ScreenerScreen(vm, openStock) }
            composable("portfolio") { PortfolioScreen(vm, openStock) }
            composable("watchlist") { WatchlistScreen(vm, openStock) }
            composable("alerts") { AlertsScreen(vm) }
            composable("settings") { SettingsScreen(vm) }
            composable("more") {
                MoreScreen(
                    onScreener = { nav.navigate("screener") },
                    onAlerts = { nav.navigate("alerts") },
                    onSettings = { nav.navigate("settings") },
                )
            }
            composable(
                "detail/{market}/{symbol}",
                arguments = listOf(navArgument("market") { type = NavType.StringType }, navArgument("symbol") { type = NavType.StringType }),
                enterTransition = { slideInHorizontally(tween(260)) { it / 8 } + fadeIn(tween(260)) },
                popExitTransition = { slideOutHorizontally(tween(220)) { it / 8 } + fadeOut(tween(180)) },
            ) { e ->
                val market = e.arguments?.getString("market") ?: "US"
                val symbol = Uri.decode(e.arguments?.getString("symbol") ?: "")
                DetailScreen(vm, symbol, market, onBack = { nav.popBackStack() }, onOpenChat = {
                    nav.navigate("stock-chat/$market/${Uri.encode(symbol)}")
                })
            }
            composable(
                "stock-chat/{market}/{symbol}",
                arguments = listOf(navArgument("market") { type = NavType.StringType }, navArgument("symbol") { type = NavType.StringType }),
                enterTransition = { slideInHorizontally(tween(260)) { it / 8 } + fadeIn(tween(260)) },
                popExitTransition = { slideOutHorizontally(tween(220)) { it / 8 } + fadeOut(tween(180)) },
            ) { e ->
                StockChatScreen(
                    vm,
                    Uri.decode(e.arguments?.getString("symbol") ?: ""),
                    e.arguments?.getString("market") ?: "US",
                    onBack = { nav.popBackStack() },
                )
            }
        }
    }
}

private val Color0F1A33 = androidx.compose.ui.graphics.Color(0xFF0F1A33)
