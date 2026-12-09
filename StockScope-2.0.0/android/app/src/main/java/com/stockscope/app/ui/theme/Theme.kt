package com.stockscope.app.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

object SC {
    val Bg = Color(0xFF0A1226)
    val Surface = Color(0xFF111C36)
    val SurfaceHi = Color(0xFF17254A)
    val Outline = Color(0xFF263459)
    val Text = Color(0xFFE6EBF5)
    val Muted = Color(0xFF8A97B5)
    val Green = Color(0xFF22C55E)
    val Red = Color(0xFFEF4444)
    val Amber = Color(0xFFF59E0B)
    val Blue = Color(0xFF5B8DEF)
    val Purple = Color(0xFFA78BFA)
    val Neutral = Color(0xFF94A3B8)

    fun verdict(v: String?): Color = when (v) {
        "Strong Buy" -> Color(0xFF16A34A)
        "Buy" -> Green
        "Hold" -> Amber
        "Avoid" -> Red
        else -> Neutral
    }

    fun risk(r: String?): Color = when (r) {
        "Low" -> Green
        "Medium" -> Blue
        "High" -> Amber
        "Very High" -> Red
        else -> Neutral
    }

    fun change(v: Double?): Color = when {
        v == null -> Neutral
        v > 0 -> Green
        v < 0 -> Red
        else -> Neutral
    }
}

private val scheme = darkColorScheme(
    primary = SC.Blue, onPrimary = Color.White,
    secondary = SC.Green, onSecondary = Color.Black,
    background = SC.Bg, onBackground = SC.Text,
    surface = SC.Surface, onSurface = SC.Text,
    surfaceVariant = SC.SurfaceHi, onSurfaceVariant = SC.Muted,
    outline = SC.Outline, error = SC.Red,
)

private val typo = Typography(
    headlineSmall = TextStyle(fontSize = 22.sp, fontWeight = FontWeight.Bold),
    titleLarge = TextStyle(fontSize = 19.sp, fontWeight = FontWeight.SemiBold),
    titleMedium = TextStyle(fontSize = 15.sp, fontWeight = FontWeight.SemiBold),
    titleSmall = TextStyle(fontSize = 13.sp, fontWeight = FontWeight.SemiBold),
    bodyLarge = TextStyle(fontSize = 14.sp),
    bodyMedium = TextStyle(fontSize = 13.sp, lineHeight = 18.sp),
    bodySmall = TextStyle(fontSize = 11.5.sp, lineHeight = 15.sp),
    labelSmall = TextStyle(fontSize = 10.sp, fontWeight = FontWeight.Medium),
    labelMedium = TextStyle(fontSize = 11.sp, fontWeight = FontWeight.Medium),
)

val Mono = FontFamily.Monospace

/** Dark navy is the default and only palette: the app is designed as a dark, terminal-style research tool. */
@Composable
fun StockScopeTheme(content: @Composable () -> Unit) {
    @Suppress("UNUSED_VARIABLE") val sys = isSystemInDarkTheme()
    MaterialTheme(colorScheme = scheme, typography = typo, content = content)
}
