package com.stockscope.app.ui.theme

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
    val Bg = Color(0xFFF4F7FB)
    val Surface = Color(0xFFFFFFFF)
    val SurfaceHi = Color(0xFFEAF0F7)
    val Outline = Color(0xFFD7E0EB)
    val Text = Color(0xFF17243A)
    val Muted = Color(0xFF52627A)
    val Green = Color(0xFF22C55E)
    val Red = Color(0xFFEF4444)
    val Amber = Color(0xFFF59E0B)
    val Blue = Color(0xFF2457C5)
    val Purple = Color(0xFF7050B5)
    val Neutral = Color(0xFF65758B)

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

private val lightScheme = lightColorScheme(
    primary = Color(0xFF2457C5), onPrimary = Color.White,
    secondary = Color(0xFF16794A), onSecondary = Color.White,
    background = SC.Bg, onBackground = SC.Text,
    surface = SC.Surface, onSurface = SC.Text,
    surfaceVariant = SC.SurfaceHi, onSurfaceVariant = SC.Muted,
    outline = SC.Outline, error = Color(0xFFB42318),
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

/** High-contrast light theme: readable regardless of device dark-mode settings. */
@Composable
fun StockScopeTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = lightScheme, typography = typo, content = content)
}
