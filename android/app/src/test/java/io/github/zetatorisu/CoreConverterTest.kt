package io.github.zetatorisu

import io.github.zetatorisu.core.ConvertOptions
import io.github.zetatorisu.core.ExportOptions
import io.github.zetatorisu.core.RisuConverter
import io.github.zetatorisu.core.RisuExporter
import io.github.zetatorisu.core.ZetaParseException
import io.github.zetatorisu.core.ZetaParser
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.ByteArrayInputStream
import java.util.zip.ZipInputStream

class CoreConverterTest {

    private fun makeRscHtml(plotObj: JSONObject, textChunks: Map<String, String> = emptyMap()): String {
        val sb = StringBuilder()
        for ((cid, text) in textChunks) {
            val byteLen = text.toByteArray(Charsets.UTF_8).size
            sb.append("$cid:T${byteLen.toString(16)},$text")
        }
        val wrapped = JSONObject().put("plot", plotObj).toString()
        sb.append("1a:$wrapped\n")
        val escaped = JSONObject.quote(sb.toString())
        val inner = escaped.substring(1, escaped.length - 1)
        return """<!doctype html><html><head><title>Synthetic - 제타</title></head><body><script>self.__next_f.push([1,"$inner"])</script></body></html>"""
    }

    @Test
    fun testShareTextExtractionAndUrlValidation() {
        val uid = "11111111-2222-3333-4444-555555555555"
        val shared = "멋진 캐릭터 - 제타\nhttps://zeta-ai.io/ko/plots/$uid/profile?share_id=xyz123"
        val extracted = ZetaParser.extractFirstZetaUrl(shared)
        assertEquals("https://zeta-ai.io/ko/plots/$uid/profile?share_id=xyz123", extracted)

        val (norm, plotId) = ZetaParser.normalizeZetaUrl(extracted!!)
        assertEquals("https://zeta-ai.io/ko/plots/$uid/profile", norm)
        assertEquals(uid, plotId)

        val (normJa, _) = ZetaParser.normalizeZetaUrl("https://www.zeta-ai.io/ja/plots/$uid")
        assertEquals("https://zeta-ai.io/ja/plots/$uid/profile", normJa)

        for (bad in listOf(
            "https://zeta-ai.io/auth/login",
            "https://example.com/ko/plots/$uid/profile",
            "javascript:alert(1)",
            "https://zeta-ai.io/ko/plots/invalid/profile",
        )) {
            try {
                ZetaParser.normalizeZetaUrl(bad)
                fail("Should reject invalid URL: $bad")
            } catch (_: ZetaParseException) {
                // expected
            }
        }
    }

    @Test
    fun testRscMultibyteKoreanChunkDecoding() {
        val korean = "별빛 도서관의 사서 아리아 🌟\n고대 서적을 수호한다."
        val byteLen = korean.toByteArray(Charsets.UTF_8).size
        val stream = "91:T${byteLen.toString(16)},${korean}92:{\"ok\":true}\n"
        val chunks = ZetaParser.parseRscChunks(stream)
        assertEquals(korean, chunks["91"])
        assertEquals("{\"ok\":true}", chunks["92"])
    }

    @Test
    fun testParseAboutLayoutFoldersCharxAndPngRoundTrip() {
        val worldText = "하늘 위에 떠 있는 시계탑 도시 에테리아.\n마력과 태엽이 공존한다."
        val plotJson = JSONObject().apply {
            put("id", "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
            put("name", "시계탑의 기록자")
            put("shortDescription", "Guest와 시계탑 사서의 만남")
            put("longDescription", JSONObject.NULL)
            put("isLongDescriptionPublic", true)
            put("isAboutPublic", true)
            put("isExampleConversationPublic", false)
            put("isPrivate", false)
            put("imageUrl", "https://image.zeta-ai.io/profile-image/example/main.png")
            put(
                "about",
                JSONObject()
                    .put("contents", JSONArray().put(JSONObject().put("type", "text").put("content", "\$91")))
                    .put(
                        "characters",
                        JSONArray().put(
                            JSONObject()
                                .put("characterId", "c1")
                                .put("name", "아리아")
                                .put("description", "차분한 사서")
                        )
                    )
            )
            put(
                "characters",
                JSONArray()
                    .put(
                        JSONObject()
                            .put("id", "c1")
                            .put("name", "아리아")
                            .put("description", JSONObject.NULL)
                            .put("imageUrl", "https://image.zeta-ai.io/profile-image/example/c1.png")
                    )
                    .put(
                        JSONObject()
                            .put("id", "c2")
                            .put("name", "아리아")
                            .put("description", "그림자 분신")
                            .put("imageUrl", "https://image.zeta-ai.io/profile-image/example/c2.png")
                    )
            )
            put(
                "intros",
                JSONArray().put(
                    JSONObject()
                        .put("id", "i1")
                        .put(
                            "conversation",
                            JSONObject().put(
                                "messages",
                                JSONArray().put(
                                    JSONObject()
                                        .put("type", "text")
                                        .put("senderType", "BOT")
                                        .put("senderId", "c1")
                                        .put("content", "어서 오세요, Guest님.")
                                )
                            )
                        )
                )
            )
            put(
                "lorebooks",
                JSONArray()
                    .put(
                        JSONObject()
                            .put("id", "lb-1")
                            .put("title", "에테리아 세계관")
                            .put("isSharingEnabled", true)
                            .put("blacklisted", false)
                            .put(
                                "items",
                                JSONArray().put(
                                    JSONObject()
                                        .put("id", "it-1")
                                        .put("name", "태엽 마법")
                                        .put("keywords", JSONArray().put("태엽").put("마법"))
                                        .put("content", "시간을 늦추는 마법.")
                                        .put("sequence", 0)
                                        .put("blacklisted", false)
                                )
                            )
                    )
                    .put(
                        JSONObject()
                            .put("id", "lb-2")
                            .put("title", "문체 규칙")
                            .put("isSharingEnabled", true)
                            .put("blacklisted", false)
                            .put(
                                "items",
                                JSONArray().put(
                                    JSONObject()
                                        .put("id", "it-2")
                                        .put("name", "핵심 규칙")
                                        .put("keywords", JSONArray())
                                        .put("content", "항상 서사적 문체를 유지한다.")
                                        .put("sequence", 0)
                                        .put("blacklisted", false)
                                )
                            )
                    )
            )
            put("creator", JSONObject().put("nickname", "테스터").put("username", "tester"))
            put("hashtags", JSONArray().put("판타지").put("도서관"))
            put("createdAt", "2026-09-01T00:00:00Z")
        }

        val html = makeRscHtml(plotJson, mapOf("91" to worldText))
        val plot = ZetaParser.parseZetaHtml(
            html,
            "https://zeta-ai.io/ko/plots/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee/profile",
        )
        assertEquals("시계탑의 기록자", plot.name)
        assertEquals(listOf(worldText), plot.aboutTexts)
        assertEquals(2, plot.lorebooks.size)

        // 1. Native RisuNest / RisuAI lorebook with folders
        val convOpts = ConvertOptions(
            includeLorebooks = true,
            replaceGuestPlaceholder = true,
            groupLorebooksInFolders = true,
        )
        val nativeLb = RisuConverter.buildRisuNativeLorebook(plot, convOpts)
        assertEquals("risu", nativeLb.getString("type"))
        assertEquals(1, nativeLb.getInt("ver"))
        val lbData = nativeLb.getJSONArray("data")
        assertEquals(4, lbData.length())
        assertEquals("folder", lbData.getJSONObject(0).getString("mode"))
        assertEquals("${RisuConverter.RISU_FOLDER_PREFIX}lb-1", lbData.getJSONObject(0).getString("key"))
        assertEquals("${RisuConverter.RISU_FOLDER_PREFIX}lb-1", lbData.getJSONObject(1).getString("folder"))
        assertEquals("태엽, 마법", lbData.getJSONObject(1).getString("key"))
        assertTrue(lbData.getJSONObject(3).getBoolean("alwaysActive"))

        // 2. .charx export with embedded icon + x-risu-asset + collision-safe ASCII paths
        val fakePng = RisuExporter.makePlaceholderPng(16, 16)
        val expOpts = ExportOptions(convert = convOpts, includeImage = true, includeExtraImages = true)
        val charx = RisuExporter.exportCharxBytes(
            plot = plot,
            options = expOpts,
            imageDownloader = { _, _ -> fakePng to "png" },
        )
        val zipEntries = HashMap<String, ByteArray>()
        ZipInputStream(ByteArrayInputStream(charx)).use { zis ->
            while (true) {
                val entry = zis.nextEntry ?: break
                zipEntries[entry.name] = zis.readBytes()
            }
        }
        assertTrue("card.json" in zipEntries)
        assertTrue("assets/icon/images/main.png" in zipEntries)
        assertTrue("assets/other/asset_1.png" in zipEntries)
        assertTrue("assets/other/asset_2.png" in zipEntries)

        val card = JSONObject(zipEntries["card.json"]!!.toString(Charsets.UTF_8))
        assertEquals("chara_card_v3", card.getString("spec"))
        val cardData = card.getJSONObject("data")
        assertTrue(cardData.getString("first_mes").contains("{{user}}"))
        val assets = cardData.getJSONArray("assets")
        assertEquals("icon", assets.getJSONObject(0).getString("type"))
        assertEquals("embeded://assets/icon/images/main.png", assets.getJSONObject(0).getString("uri"))
        assertEquals("x-risu-asset", assets.getJSONObject(1).getString("type"))
        assertEquals("embeded://assets/other/asset_1.png", assets.getJSONObject(1).getString("uri"))

        // 3. .png card tEXt chunk round-trip
        val pngBytes = RisuExporter.exportPngBytes(
            plot = plot,
            options = ExportOptions(convert = convOpts, includeImage = false),
        )
        val textChunks = RisuExporter.readPngTextChunks(pngBytes)
        assertTrue("ccv3" in textChunks)
        assertTrue("chara" in textChunks)
        val decodedV3 = JSONObject(RisuExporter.base64Decode(textChunks["ccv3"]!!).toString(Charsets.UTF_8))
        val decodedV2 = JSONObject(RisuExporter.base64Decode(textChunks["chara"]!!).toString(Charsets.UTF_8))
        assertEquals("chara_card_v3", decodedV3.getString("spec"))
        assertEquals("chara_card_v2", decodedV2.getString("spec"))

        // 4. Verify no UTF-8 BOM on JSON exports (RisuNest intake_classifier.rs rule)
        val jsonBytes = RisuExporter.exportJsonBytes(plot, expOpts)
        assertFalse(
            jsonBytes.size >= 3 &&
                jsonBytes[0] == 0xEF.toByte() &&
                jsonBytes[1] == 0xBB.toByte() &&
                jsonBytes[2] == 0xBF.toByte()
        )
    }

    @Test
    fun testPrivatePlotRejected() {
        val priv = JSONObject()
            .put("id", "12345678-1234-1234-1234-1234567890ab")
            .put("name", "비공개")
            .put("isLongDescriptionPublic", false)
            .put("isPrivate", true)
        try {
            ZetaParser.parseZetaHtml(makeRscHtml(priv))
            fail("Private plot must be rejected")
        } catch (_: ZetaParseException) {
            // expected
        }
    }
}
