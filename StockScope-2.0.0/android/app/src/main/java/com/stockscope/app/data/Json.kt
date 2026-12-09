package com.stockscope.app.data

import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import com.google.gson.JsonParser

/** Tolerant JSON accessors. Missing or null values stay null so the UI can say "Unavailable" instead of inventing data. */
fun JsonElement?.asObjOrNull(): JsonObject? = if (this != null && this.isJsonObject) this.asJsonObject else null
fun JsonElement?.asArrOrNull(): JsonArray? = if (this != null && this.isJsonArray) this.asJsonArray else null

fun JsonObject?.el(key: String): JsonElement? {
    val e = this?.get(key) ?: return null
    return if (e is JsonNull) null else e
}

fun JsonObject?.str(key: String): String? {
    val e = el(key) ?: return null
    return if (e.isJsonPrimitive) e.asString else null
}

fun JsonObject?.num(key: String): Double? {
    val e = el(key) ?: return null
    if (!e.isJsonPrimitive) return null
    val p = e.asJsonPrimitive
    return when {
        p.isNumber -> p.asDouble.takeIf { it.isFinite() }
        p.isString -> p.asString.toDoubleOrNull()?.takeIf { it.isFinite() }
        else -> null
    }
}

fun JsonObject?.bool(key: String): Boolean? {
    val e = el(key) ?: return null
    if (!e.isJsonPrimitive) return null
    val p = e.asJsonPrimitive
    return when {
        p.isBoolean -> p.asBoolean
        p.isNumber -> p.asInt != 0
        else -> null
    }
}

fun JsonObject?.obj(key: String): JsonObject? = el(key).asObjOrNull()

fun JsonObject?.objs(key: String): List<JsonObject> =
    el(key).asArrOrNull()?.mapNotNull { it.asObjOrNull() } ?: emptyList()

fun JsonObject?.strs(key: String): List<String> =
    el(key).asArrOrNull()?.mapNotNull { if (it.isJsonPrimitive) it.asString else null } ?: emptyList()

fun JsonObject?.nums(key: String): List<Double?> =
    el(key).asArrOrNull()?.map { if (it.isJsonPrimitive && it.asJsonPrimitive.isNumber) it.asDouble else null } ?: emptyList()

fun parseJson(text: String): JsonElement = JsonParser.parseString(text)

fun jsonObj(vararg pairs: Pair<String, Any?>): JsonObject {
    val o = JsonObject()
    for ((k, v) in pairs) {
        when (v) {
            null -> {}
            is String -> o.addProperty(k, v)
            is Number -> o.addProperty(k, v)
            is Boolean -> o.addProperty(k, v)
            is JsonElement -> o.add(k, v)
            else -> o.addProperty(k, v.toString())
        }
    }
    return o
}
