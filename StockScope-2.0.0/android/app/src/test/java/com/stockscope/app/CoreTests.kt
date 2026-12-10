package com.stockscope.app

import com.stockscope.app.data.*
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.time.Instant

class FormatTests {
    @Test fun missingValuesAreLabelledUnavailable() {
        assertEquals(UNAVAILABLE, fmtPrice(null))
        assertEquals(UNAVAILABLE, fmtPct(null))
        assertEquals(UNAVAILABLE, fmtCompact(null))
        assertEquals(UNAVAILABLE, fmtRatioPct(null))
    }

    @Test fun pricesUseCurrencySymbols() {
        assertEquals("$129.91", fmtPrice(129.91, "USD"))
        assertEquals("C$1,327.10", fmtPrice(1327.1, "CAD"))
    }

    @Test fun compactNumbers() {
        assertEquals("3.14T", fmtCompact(3.14e12))
        assertEquals("$148.72B", fmtCompact(1.4872e11, "USD"))
    }

    @Test fun displaySymbolStripsDefaultTsxOnly() {
        assertEquals("SHOP", displaySymbol("SHOP.TO"))
        assertEquals("ABC.V", displaySymbol("ABC.V"))
        assertEquals("AAPL", displaySymbol("AAPL"))
    }

    @Test fun canadianTickersGetProviderSuffixes() {
        assertEquals("SHOP.TO", providerSymbol("shop", "CA"))
        assertEquals("RY.TO", providerSymbol("RY.TO", "CA"))
        assertEquals("ABC.V", providerSymbol("abc.v", "CA"))
        assertEquals("RCI-B.TO", providerSymbol("rci.b", "CA"))
        assertEquals("^GSPTSE", providerSymbol("^GSPTSE", "CA"))
        assertEquals("AAPL", providerSymbol("aapl", "US"))
    }

    @Test fun unsupportedSavedMarketFallsBackToUs() {
        assertEquals("US", sanitizeMarket("IN"))
        assertEquals("US", sanitizeMarket(null))
        assertEquals("CA", sanitizeMarket("ca"))
        assertEquals("Canada", marketLabel("CA"))
    }

    @Test fun delayedDataIsNeverLabelledLive() {
        assertEquals("Delayed", dataStatusLabel("delayed"))
        assertNotEquals("Live", dataStatusLabel("delayed"))
        assertEquals("Status unknown", dataStatusLabel(null))
        assertEquals("Status unknown", dataStatusLabel("live"))   // unrecognised values never become "live"
    }

    @Test fun ageText() {
        val now = Instant.parse("2026-12-08T12:00:00Z")
        assertEquals("5m ago", ageText("2026-12-08T11:55:00+00:00", now))
        assertEquals("3h ago", ageText("2026-12-08T09:00:00Z", now))
        assertEquals(UNAVAILABLE, ageText(null, now))
    }

    @Test fun disclaimerTextIsExact() {
        assertTrue(DISCLAIMER.startsWith("StockScope provides educational market research and analytical signals."))
        assertTrue(DISCLAIMER.endsWith("including possible loss of principal."))
    }
}

class JsonTests {
    @Test fun nullsAndMissingStayNull() {
        val o = parseJson("""{"a":1.5,"b":null,"c":"x","d":"2.5","e":true,"f":[{"k":1},{"k":2}]}""").asObjOrNull()
        assertEquals(1.5, o.num("a")!!, 0.0)
        assertNull(o.num("b")); assertNull(o.num("zzz")); assertNull(o.str("b"))
        assertEquals(2.5, o.num("d")!!, 0.0)
        assertEquals(true, o.bool("e"))
        assertEquals(2, o.objs("f").size)
        assertNull(o.num("c"))
    }
}

class ScoringTests {
    @Test fun weightsAlwaysNormaliseToHundred() {
        val n = Weights(60.0, 60.0, 30.0, 50.0).normalized()
        assertEquals(100.0, n.technical + n.fundamental + n.sentiment + n.risk, 1e-9)
        assertEquals(30.0, n.technical, 1e-9)   // 60 of 200 total
    }

    @Test fun zeroWeightsFallBackToDefaults() {
        assertEquals(Weights(), Weights(0.0, 0.0, 0.0, 0.0).normalized().let { Weights(it.technical, it.fundamental, it.sentiment, it.risk) })
    }

    @Test fun defaultThresholdsMatchSpec() {
        val t = Thresholds()
        assertEquals("Strong Buy", t.verdictFor(85.0)); assertEquals("Buy", t.verdictFor(84.9)); assertEquals("Buy", t.verdictFor(70.0))
        assertEquals("Hold", t.verdictFor(69.9)); assertEquals("Hold", t.verdictFor(45.0)); assertEquals("Avoid", t.verdictFor(44.9))
    }

    @Test fun thresholdsAreForcedIntoOrder() {
        val t = Thresholds(strongBuy = 50.0, buy = 80.0, hold = 90.0).sanitized()
        assertTrue(t.hold < t.buy && t.buy < t.strongBuy && t.strongBuy <= 100.0)
    }
}

class ApiClientTests {
    @get:Rule val tmp = TemporaryFolder()
    private lateinit var server: MockWebServer
    private lateinit var config: ConnectionConfig

    @Before fun setUp() {
        server = MockWebServer().also { it.start() }
        config = object : ConnectionConfig {
            override val baseUrl = server.url("/").toString()
            override val apiKey = "test-key"
            override val deviceId = "device-12345678"
        }
    }

    @After fun tearDown() { runCatching { server.shutdown() } }

    @Test fun sendsAuthAndDeviceHeaders() = runBlocking {
        server.enqueue(MockResponse().setBody("""{"ok":true}"""))
        val api = ApiClient(config, tmp.newFolder())
        val r = api.get("api/health", mapOf("market" to "US", "empty" to null))
        assertFalse(r.fromCache)
        val req = server.takeRequest()
        assertEquals("test-key", req.getHeader("X-API-Key"))
        assertEquals("device-12345678", req.getHeader("X-Device-Id"))
        assertEquals("/api/health?market=US", req.path)
    }

    @Test fun authFailureGivesClearMessage() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(401).setBody("""{"detail":"Invalid API key"}"""))
        val api = ApiClient(config, tmp.newFolder())
        try { api.get("api/home"); fail("expected failure") } catch (e: ApiException) {
            assertEquals(401, e.code); assertTrue(e.message!!.contains("API key"))
        }
    }

    @Test fun serverErrorsAreNotMaskedByCache() = runBlocking {
        val dir = tmp.newFolder()
        val api = ApiClient(config, dir)
        server.enqueue(MockResponse().setBody("""{"v":1}"""))
        api.get("api/x")
        server.enqueue(MockResponse().setResponseCode(500).setBody("""{"detail":"boom"}"""))
        try { api.get("api/x"); fail("expected failure") } catch (e: ApiException) { assertEquals(500, e.code) }
    }

    @Test fun networkFailureFallsBackToLastGoodResponseAndIsFlagged() = runBlocking {
        val dir = tmp.newFolder()
        val api = ApiClient(config, dir)
        server.enqueue(MockResponse().setBody("""{"price":123.4}"""))
        val first = api.get("api/quote/NVDA")
        assertFalse(first.fromCache)
        server.shutdown()
        val second = api.get("api/quote/NVDA")
        assertTrue(second.fromCache)
        assertEquals(123.4, second.obj.num("price")!!, 0.0)
        assertNotNull(second.cachedAtMillis)
    }

    @Test fun noCacheMeansHonestError() = runBlocking {
        server.shutdown()
        val api = ApiClient(config, tmp.newFolder())
        try { api.get("api/never-fetched"); fail("expected failure") } catch (e: ApiException) {
            assertTrue(e.message!!.contains("Cannot reach"))
        }
    }

    @Test fun malformedJsonIsReportedNotCrashing() = runBlocking {
        server.enqueue(MockResponse().setBody("<html>not json</html>"))
        val api = ApiClient(config, tmp.newFolder())
        try { api.get("api/x"); fail("expected failure") } catch (e: ApiException) { assertTrue(e.message!!.contains("unreadable")) }
    }

    @Test fun postSendsJsonBody() = runBlocking {
        server.enqueue(MockResponse().setBody("""{"id":1}"""))
        val api = ApiClient(config, null)
        api.post("api/portfolio", jsonObj("symbol" to "NVDA", "quantity" to 10, "avg_cost" to 120.5))
        val req = server.takeRequest()
        assertEquals("POST", req.method)
        assertTrue(req.body.readUtf8().contains("\"quantity\":10"))
    }

    @Test fun baseUrlNormalisation() {
        assertEquals("https://x.onrender.com/", ApiClient.normalizeBase("x.onrender.com"))
        assertEquals("https://x.com/", ApiClient.normalizeBase(" https://x.com "))
        assertEquals("http://10.0.2.2:8000/", ApiClient.normalizeBase("http://10.0.2.2:8000"))
    }
}
