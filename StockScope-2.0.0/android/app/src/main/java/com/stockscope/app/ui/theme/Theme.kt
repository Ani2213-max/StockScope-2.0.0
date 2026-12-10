package com.stockscope.app.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

object SC {
    val Bg = Color(0xFF081321)
    val Surface = Color(0xFF14253A)
    val SurfaceHi = Color(0xFF1C324C)
    val Outline = Color(0xFF36536F)
    val Text = Color(0xFFF4F8FF)
    val Muted = Color(0xFFB2C2D5)
    val Green = Color(0xFF22C55E)
    val Red = Color(0xFFEF4444)
    val Amber = Color(0xFFF59E0B)
    val Blue = Color(0xFF54D6FF)
    val Purple = Color(0xFFB9A2FF)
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

private val darkScheme = darkColorScheme(
    primary = SC.Blue, onPrimary = Color(0xFF061827),
    secondary = SC.Green, onSecondary = Color(0xFF06130D),
    background = SC.Bg, onBackground = SC.Text,
    surface = SC.Surface, onSurface = SC.Text,
    surfaceVariant = SC.SurfaceHi, onSurfaceVariant = SC.Muted,
    outline = SC.Outline, error = SC.Red,
)

private val lightScheme = lightColorScheme(
    primary = Color(0xFF315FC4), onPrimary = Color.White,
    secondary = Color(0xFF16834B), onSecondary = Color.White,
    background = Color(0xFFF4F6FA), onBackground = Color(0xFF142033),
    surface = Color.White, onSurface = Color(0xFF142033),
    surfaceVariant = Color(0xFFE9EEF6), onSurfaceVariant = Color(0xFF52627A),
    outline = Color(0xFFD5DDE9), error = Color(0xFFB42318),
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

/** Dark-first theme; follows the device appearance so a light palette remains available. */
@Composable
fun StockScopeTheme(content: @Composable () -> Unit) {
    val dark = isSystemInDarkTheme()
    MaterialTheme(colorScheme = if (dark) darkScheme else lightScheme, typography = typo, content = content)
}
