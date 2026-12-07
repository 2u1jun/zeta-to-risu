package io.github.zetatorisu.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL
import java.util.zip.GZIPInputStream
import java.util.zip.InflaterInputStream

/**
 * Parser for publicly visible Zeta (zeta-ai.io) character/plot pages.
 *
 * Strictly reads only public HTML rendered for unauthenticated visitors on
 * allowed paths (`robots.txt`: Allow /, Disallow /auth/). Performs no
 * authentication bypass, anti-bot circumvention, or private API access.
 */
object ZetaParser {

    const val VERSION = "0.4.0"
    const val DEFAULT_USER_AGENT =
        "zeta-to-risu/$VERSION (+https://github.com/2u1jun/zeta-to-risu; public-page single-URL converter)"

    private val ALLOWED_HOSTS = setOf("zeta-ai.io", "www.zeta-ai.io")
    private val URL_IN_TEXT_RE = Regex("""https?://(?:www\.)?zeta-ai\.io/[^\s"<>]+""")
    private val PLOT_PATH_RE = Regex(
        """^/(?:([a-z]{2}(?:-[A-Z]{2})?)/)?plots/([0-9a-fA-F-]{36})(?:/profile)?/?$"""
    )
    private const val RSC_PUSH_PREFIX = "self.__next_f.push([1,\""
    private val LD_JSON_RE = Regex(
        """<script[^>]+type=["']application/ld\+json["'][^>]*>(.*?)</script>""",
        setOf(RegexOption.DOT_MATCHES_ALL, RegexOption.IGNORE_CASE),
    )
    private val META_TAG_RE = Regex("""<meta\s+([^>]+)>""", RegexOption.IGNORE_CASE)
    private val META_ATTR_RE = Regex("""([a-zA-Z0-9_:-]+)\s*=\s*["']([^"']*)["']""")
    private val RSC_REF_RE = Regex("""^\$([0-9a-fA-F]+)$""")

    /** Extract the first zeta-ai.io URL from shared text (e.g. Android Share Sheet). */
    fun extractFirstZetaUrl(text: String?): String? {
        if (text.isNullOrBlank()) return null
        return URL_IN_TEXT_RE.find(text)?.value?.trimEnd('.', ',', ')', ']', '"', '\'')
    }

    /**
     * Validate and normalize a public Zeta plot URL.
     * Returns `Pair(normalizedProfileUrl, plotId)`.
     */
    fun normalizeZetaUrl(url: String): Pair<String, String> {
        val raw = url.trim()
        if (raw.isEmpty()) {
            throw ZetaParseException("URL이 비어 있습니다.")
        }
        val uri = try {
            URI(raw)
        } catch (e: Exception) {
            throw ZetaParseException("올바른 URL 형식이 아닙니다.", e)
        }
        val scheme = uri.scheme?.lowercase() ?: ""
        if (scheme != "http" && scheme != "https") {
            throw ZetaParseException("http:// 또는 https://로 시작하는 공개 URL만 지원합니다.")
        }
        val host = uri.host?.lowercase() ?: ""
        if (host !in ALLOWED_HOSTS) {
            throw ZetaParseException("지원하지 않는 도메인입니다: '$host' (zeta-ai.io 공개 URL만 허용됩니다)")
        }
        val path = uri.rawPath ?: ""
        if (path.startsWith("/auth")) {
            throw ZetaParseException("인증 경로(/auth/*)는 robots.txt 정책에 따라 접근할 수 없습니다.")
        }
        val match = PLOT_PATH_RE.matchEntire(path)
            ?: throw ZetaParseException(
                "올바른 제타 캐릭터(플롯) 공개 URL 형식이 아닙니다. 예: https://zeta-ai.io/ko/plots/<UUID>/profile"
            )
        val lang = match.groupValues[1].ifEmpty { "ko" }
        val plotId = match.groupValues[2].lowercase()
        return "https://zeta-ai.io/$lang/plots/$plotId/profile" to plotId
    }

    fun fetchPublicHtml(url: String, timeoutMs: Int = 20_000): Pair<String, String> {
        val (normalizedUrl, _) = normalizeZetaUrl(url)
        val conn = (URL(normalizedUrl).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            instanceFollowRedirects = true
            connectTimeout = timeoutMs
            readTimeout = timeoutMs
            setRequestProperty("User-Agent", DEFAULT_USER_AGENT)
            setRequestProperty("Accept", "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8")
            setRequestProperty("Accept-Encoding", "gzip, deflate")
            setRequestProperty("Accept-Language", "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7")
        }
        try {
            val status = conn.responseCode
            if (status == 404) {
                throw ZetaParseException("캐릭터 페이지를 찾을 수 없습니다 (HTTP 404). 비공개이거나 삭제된 플롯일 수 있습니다.")
            }
            if (status == 401 || status == 403) {
                throw ZetaParseException("공개 접근이 허용되지 않은 페이지입니다 (HTTP $status). 본 앱은 접근 제한을 우회하지 않습니다.")
            }
            if (status >= 400) {
                throw ZetaParseException("공개 페이지를 불러오지 못했습니다 (HTTP $status).")
            }
            val encoding = (conn.contentEncoding ?: "").lowercase()
            val rawStream = conn.inputStream
            val decodedStream = when {
                "gzip" in encoding -> GZIPInputStream(rawStream)
                "deflate" in encoding -> InflaterInputStream(rawStream)
                else -> rawStream
            }
            val bytes = decodedStream.use { it.readBytes() }
            return bytes.toString(Charsets.UTF_8) to normalizedUrl
        } catch (e: ZetaParseException) {
            throw e
        } catch (e: IOException) {
            throw ZetaParseException("네트워크 오류로 페이지를 불러오지 못했습니다: ${e.message}", e)
        } finally {
            conn.disconnect()
        }
    }

    fun fetchAndParseZetaUrl(url: String, timeoutMs: Int = 20_000): ZetaPlot {
        val (html, normalizedUrl) = fetchPublicHtml(url, timeoutMs)
        return parseZetaHtml(html, normalizedUrl)
    }

    fun unescapeJsonString(escaped: String): String {
        val sb = StringBuilder(escaped.length)
        var i = 0
        val n = escaped.length
        while (i < n) {
            val ch = escaped[i]
            if (ch == '\\' && i + 1 < n) {
                when (val next = escaped[i + 1]) {
                    '"' -> { sb.append('"'); i += 2 }
                    '\\' -> { sb.append('\\'); i += 2 }
                    '/' -> { sb.append('/'); i += 2 }
                    'b' -> { sb.append('\b'); i += 2 }
                    'f' -> { sb.append('\u000C'); i += 2 }
                    'n' -> { sb.append('\n'); i += 2 }
                    'r' -> { sb.append('\r'); i += 2 }
                    't' -> { sb.append('\t'); i += 2 }
                    'u' -> {
                        if (i + 5 < n) {
                            val hex = escaped.substring(i + 2, i + 6)
                            val code = hex.toIntOrNull(16)
                            if (code != null) {
                                sb.append(code.toChar())
                                i += 6
                            } else {
                                sb.append(ch)
                                i += 1
                            }
                        } else {
                            sb.append(ch)
                            i += 1
                        }
                    }
                    else -> { sb.append(next); i += 2 }
                }
            } else {
                sb.append(ch)
                i += 1
            }
        }
        return sb.toString()
    }

    /**
     * Extract and concatenate Next.js App Router RSC flight payload strings iteratively.
     * Avoids `java.util.regex` alternation `(?:[^"\\]|\\.)*` which can throw StackOverflowError
     * on large RSC payloads on Android/JVM.
     */
    fun extractRscStream(htmlText: String): String {
        val sb = StringBuilder()
        val n = htmlText.length
        var pos = 0
        while (pos < n) {
            val idx = htmlText.indexOf(RSC_PUSH_PREFIX, pos)
            if (idx == -1) break
            val start = idx + RSC_PUSH_PREFIX.length
            var i = start
            var escaped = false
            var endQuote = -1
            while (i < n) {
                val c = htmlText[i]
                if (escaped) {
                    escaped = false
                } else if (c == '\\') {
                    escaped = true
                } else if (c == '"') {
                    endQuote = i
                    break
                }
                i++
            }
            if (endQuote == -1) break
            if (endQuote + 2 <= n && htmlText.startsWith("])", endQuote + 1)) {
                sb.append(unescapeJsonString(htmlText.substring(start, endQuote)))
            }
            pos = endQuote + 1
        }
        return sb.toString()
    }

    /**
     * Parse Next.js RSC flight chunks (`id:payload` and `id:T<hex_bytes>,<utf8>`).
     * Operates directly on UTF-8 bytes so multibyte text chunk lengths are exact.
     */
    fun parseRscChunks(stream: String): Map<String, String> {
        val raw = stream.toByteArray(Charsets.UTF_8)
        val chunks = LinkedHashMap<String, String>()
        var i = 0
        val n = raw.size

        while (i < n) {
            while (i < n && (raw[i] == 10.toByte() || raw[i] == 13.toByte())) {
                i++
            }
            if (i >= n) break

            var colon = i
            while (colon < n && raw[colon] != ':'.code.toByte()) colon++
            if (colon >= n) break

            val chunkId = String(raw, i, colon - i, Charsets.UTF_8).trim()
            i = colon + 1
            if (i >= n) break

            if (raw[i] == 'T'.code.toByte()) {
                var comma = i + 1
                while (comma < n && raw[comma] != ','.code.toByte()) comma++
                if (comma >= n) break

                val lenHex = String(raw, i + 1, comma - (i + 1), Charsets.US_ASCII).trim()
                val byteLen = lenHex.toIntOrNull(16)
                if (byteLen == null || byteLen < 0) {
                    var nl = i
                    while (nl < n && raw[nl] != 10.toByte()) nl++
                    i = if (nl >= n) n else nl + 1
                    continue
                }
                val start = comma + 1
                val end = minOf(start + byteLen, n)
                chunks[chunkId] = String(raw, start, end - start, Charsets.UTF_8)
                i = end
            } else {
                var nl = i
                while (nl < n && raw[nl] != 10.toByte()) nl++
                chunks[chunkId] = String(raw, i, nl - i, Charsets.UTF_8)
                i = if (nl >= n) n else nl + 1
            }
        }
        return chunks
    }

    private fun resolveRscRefs(value: Any?, chunks: Map<String, String>, depth: Int = 0): Any? {
        if (value == null || value === JSONObject.NULL || depth > 16) return value
        return when (value) {
            is String -> {
                if (value.startsWith("$$")) return value.substring(1)
                val m = RSC_REF_RE.matchEntire(value)
                if (m != null) {
                    val target = chunks[m.groupValues[1]]
                    if (target != null) {
                        return when {
                            target.startsWith("{") -> try {
                                resolveRscRefs(JSONObject(target), chunks, depth + 1)
                            } catch (_: Exception) {
                                target
                            }
                            target.startsWith("[") -> try {
                                resolveRscRefs(JSONArray(target), chunks, depth + 1)
                            } catch (_: Exception) {
                                target
                            }
                            target.startsWith("\"") && target.endsWith("\"") && target.length >= 2 ->
                                unescapeJsonString(target.substring(1, target.length - 1))
                            else -> target
                        }
                    }
                }
                value
            }
            is JSONArray -> {
                val out = JSONArray()
                for (idx in 0 until value.length()) {
                    out.put(resolveRscRefs(value.opt(idx), chunks, depth + 1))
                }
                out
            }
            is JSONObject -> {
                val out = JSONObject()
                val keys = value.keys()
                while (keys.hasNext()) {
                    val k = keys.next()
                    out.put(k, resolveRscRefs(value.opt(k), chunks, depth + 1))
                }
                out
            }
            else -> value
        }
    }

    /** Extract a balanced JSON object starting at [start] (which must be `{`), or null. */
    private fun extractBalancedJsonObject(text: String, start: Int): Pair<String, Int>? {
        if (start < 0 || start >= text.length || text[start] != '{') return null
        var depth = 0
        var inString = false
        var escaped = false
        var i = start
        val n = text.length
        while (i < n) {
            val c = text[i]
            if (inString) {
                if (escaped) {
                    escaped = false
                } else if (c == '\\') {
                    escaped = true
                } else if (c == '"') {
                    inString = false
                }
            } else {
                when (c) {
                    '"' -> inString = true
                    '{' -> depth++
                    '}' -> {
                        depth--
                        if (depth == 0) {
                            return text.substring(start, i + 1) to (i + 1)
                        }
                    }
                }
            }
            i++
        }
        return null
    }

    private fun findPlotJsonInRsc(stream: String, chunks: Map<String, String>): JSONObject? {
        val markers = listOf("\"isLongDescriptionPublic\"", "\"shortDescription\"", "\"lorebooks\"")
        for (marker in markers) {
            var searchPos = 0
            while (true) {
                val idx = stream.indexOf(marker, searchPos)
                if (idx == -1) break
                searchPos = idx + marker.length

                val windowStart = maxOf(0, idx - 250_000)
                val braceStarts = ArrayList<Int>()
                var p = stream.indexOf('{', windowStart)
                while (p != -1 && p <= idx) {
                    braceStarts.add(p)
                    p = stream.indexOf('{', p + 1)
                }
                for (st in braceStarts.asReversed()) {
                    val extracted = extractBalancedJsonObject(stream, st) ?: continue
                    val (jsonSlice, endPos) = extracted
                    if (endPos < idx) continue
                    val candidate = try {
                        JSONObject(jsonSlice)
                    } catch (_: Exception) {
                        continue
                    }
                    if (candidate.has("id") && candidate.has("name") && (
                            candidate.has("isLongDescriptionPublic") ||
                                candidate.has("shortDescription") ||
                                candidate.has("intros")
                            )
                    ) {
                        return resolveRscRefs(candidate, chunks) as? JSONObject
                    }
                }
            }
        }
        return null
    }

    private fun unescapeHtmlEntities(input: String): String =
        input.replace("&amp;", "&")
            .replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace("&quot;", "\"")
            .replace("&#39;", "'")
            .replace("&#x27;", "'")

    private fun extractFallbackMetadata(htmlText: String): Map<String, String> {
        val meta = HashMap<String, String>()
        for (m in LD_JSON_RE.findAll(htmlText)) {
            val obj = try {
                JSONObject(m.groupValues[1].trim())
            } catch (_: Exception) {
                continue
            }
            if (obj.nullableString("@type") == "CreativeWork") {
                obj.nullableString("name")?.let { meta["name"] = it }
                obj.nullableString("description")?.let { meta["description"] = it }
                obj.nullableString("image")?.let { meta["image"] = it }
                obj.nullableString("url")?.let { meta["url"] = it }
                obj.optJSONObject("author")?.let { author ->
                    author.nullableString("name")?.let { meta["author_name"] = it }
                    author.nullableString("additionalName")?.let { meta["author_username"] = it }
                }
                break
            }
        }

        val og = HashMap<String, String>()
        for (m in META_TAG_RE.findAll(htmlText)) {
            val attrs = HashMap<String, String>()
            for (am in META_ATTR_RE.findAll(m.groupValues[1])) {
                attrs[am.groupValues[1].lowercase()] = unescapeHtmlEntities(am.groupValues[2])
            }
            val key = attrs["property"] ?: attrs["name"]
            val value = attrs["content"]
            if (key != null && value != null) {
                og[key.lowercase()] = value
            }
        }

        if (meta["name"].isNullOrBlank() && og["og:title"] != null) {
            var title = og["og:title"]!!
            for (suffix in listOf(" - 제타", " - zeta", " | zeta")) {
                if (title.endsWith(suffix)) title = title.dropLast(suffix.length)
            }
            meta["name"] = title.trim()
        }
        if (meta["description"].isNullOrBlank() && og["og:description"] != null) {
            meta["description"] = og["og:description"]!!
        }
        if (meta["image"].isNullOrBlank() && og["og:image"] != null) {
            meta["image"] = og["og:image"]!!
        }
        if (meta["url"].isNullOrBlank() && og["og:url"] != null) {
            meta["url"] = og["og:url"]!!
        }
        return meta
    }

    private fun parseMessages(arr: JSONArray?): List<ZetaIntroMessage> {
        if (arr == null) return emptyList()
        val out = ArrayList<ZetaIntroMessage>()
        for (i in 0 until arr.length()) {
            val msg = arr.optJSONObject(i) ?: continue
            val content = msg.nullableString("content")?.trim() ?: continue
            if (content.isEmpty()) continue
            out.add(
                ZetaIntroMessage(
                    senderType = msg.nullableString("senderType") ?: "BOT",
                    senderId = msg.nullableString("senderId"),
                    speakerName = msg.nullableString("speakerName"),
                    content = content,
                )
            )
        }
        return out
    }

    fun parseZetaHtml(htmlText: String, sourceUrl: String = ""): ZetaPlot {
        val stream = extractRscStream(htmlText)
        val chunks = if (stream.isNotEmpty()) parseRscChunks(stream) else emptyMap()
        val plotData = if (stream.isNotEmpty()) findPlotJsonInRsc(stream, chunks) else null
        val fallback = extractFallbackMetadata(htmlText)

        if (plotData == null) {
            val fbUrl = fallback["url"]
            if (!fallback["name"].isNullOrBlank() && fbUrl != null && "/plots/" in fbUrl) {
                val (normUrl, plotId) = normalizeZetaUrl(sourceUrl.ifBlank { fbUrl })
                return ZetaPlot(
                    plotId = plotId,
                    sourceUrl = normUrl,
                    name = fallback["name"]!!.trim(),
                    shortDescription = fallback["description"]?.trim() ?: "",
                    creatorName = fallback["author_name"]?.trim() ?: "",
                    creatorUsername = fallback["author_username"]?.trim() ?: "",
                    coverImageUrl = fallback["image"],
                    publicFlags = mapOf(
                        "isLongDescriptionPublic" to false,
                        "isAboutPublic" to false,
                        "isExampleConversationPublic" to false,
                    ),
                )
            }
            throw ZetaParseException(
                "공개 캐릭터 정보를 찾지 못했습니다. 비공개 플롯이거나 삭제된 URL, 또는 제타 페이지 구조가 변경되었을 수 있습니다."
            )
        }

        if (plotData.optBoolean("isPrivate", false)) {
            throw ZetaParseException("비공개 설정된 캐릭터는 변환하지 않습니다.")
        }

        val plotId = plotData.nullableString("id") ?: ""
        val effectiveUrl = sourceUrl.ifBlank { fallback["url"] ?: "" }
            .ifBlank { if (plotId.isNotEmpty()) "https://zeta-ai.io/ko/plots/$plotId/profile" else "" }

        val isLongPublic = plotData.optBoolean("isLongDescriptionPublic", false)
        val isAboutPublic = plotData.optBoolean("isAboutPublic", false)
        val isExamplePublic = plotData.optBoolean("isExampleConversationPublic", false)

        // Merge characters & about.characters
        val charMap = LinkedHashMap<String, ZetaCharacter>()
        val rawChars = plotData.optJSONArray("characters")
        if (rawChars != null) {
            for (i in 0 until rawChars.length()) {
                val rc = rawChars.optJSONObject(i) ?: continue
                val cid = rc.nullableString("id") ?: ""
                val cname = rc.nullableString("name")?.trim() ?: ""
                if (cname.isEmpty()) continue
                val key = cid.ifEmpty { cname }
                val desc = rc.nullableString("description")?.trim() ?: ""
                val img = if (rc.optBoolean("isProfileImageDeletedByAbusing", false)) {
                    null
                } else {
                    rc.nullableString("imageUrl")
                }
                charMap[key] = ZetaCharacter(id = cid, name = cname, description = desc, imageUrl = img)
            }
        }

        val aboutTexts = ArrayList<String>()
        val about = plotData.optJSONObject("about")
        if (isAboutPublic && about != null) {
            val contents = about.optJSONArray("contents")
            if (contents != null) {
                for (i in 0 until contents.length()) {
                    val block = contents.optJSONObject(i) ?: continue
                    if (block.nullableString("type") == "text") {
                        val txt = block.nullableString("content")?.trim()
                        if (!txt.isNullOrEmpty()) aboutTexts.add(txt)
                    }
                }
            }
            val aboutChars = about.optJSONArray("characters")
            if (aboutChars != null) {
                for (i in 0 until aboutChars.length()) {
                    val ac = aboutChars.optJSONObject(i) ?: continue
                    val cid = ac.nullableString("characterId") ?: ""
                    val cname = ac.nullableString("name")?.trim() ?: ""
                    val cdesc = ac.nullableString("description")?.trim() ?: ""
                    val key = if (cid.isNotEmpty() && cid in charMap) cid else cname
                    val existing = charMap[key]
                    if (existing != null) {
                        charMap[key] = existing.copy(
                            name = existing.name.ifEmpty { cname },
                            description = existing.description.ifEmpty { cdesc },
                        )
                    } else if (cname.isNotEmpty()) {
                        val newKey = cid.ifEmpty { cname }
                        charMap[newKey] = ZetaCharacter(id = cid, name = cname, description = cdesc)
                    }
                }
            }
        }

        // Chat profiles
        val chatProfiles = ArrayList<ZetaChatProfile>()
        val rawProfiles = plotData.optJSONArray("chatProfiles")
        if (rawProfiles != null) {
            for (i in 0 until rawProfiles.length()) {
                val cp = rawProfiles.optJSONObject(i) ?: continue
                val summary = cp.nullableString("summary")?.trim() ?: ""
                val desc = cp.nullableString("description")?.trim() ?: ""
                if (summary.isEmpty() && desc.isEmpty()) continue
                chatProfiles.add(
                    ZetaChatProfile(
                        name = cp.nullableString("name")?.trim()?.ifEmpty { "{{user}}" } ?: "{{user}}",
                        summary = summary,
                        description = desc,
                        imageUrl = cp.nullableString("imageUrl"),
                    )
                )
            }
        }

        // Intros
        val intros = ArrayList<ZetaIntro>()
        val rawIntros = plotData.optJSONArray("intros")
        if (rawIntros != null) {
            for (i in 0 until rawIntros.length()) {
                val ri = rawIntros.optJSONObject(i) ?: continue
                val conv = ri.optJSONObject("conversation")
                val msgs = parseMessages(conv?.optJSONArray("messages"))
                if (msgs.isEmpty()) continue
                intros.add(
                    ZetaIntro(
                        id = ri.nullableString("id") ?: "",
                        name = ri.nullableString("name"),
                        description = ri.nullableString("description"),
                        coverImageUrl = ri.nullableString("coverImageUrl"),
                        messages = msgs,
                    )
                )
            }
        }

        // Example conversations (only when public)
        val exampleConvs = ArrayList<List<ZetaIntroMessage>>()
        val rawConvs = plotData.optJSONArray("conversations")
        if (isExamplePublic && rawConvs != null) {
            for (i in 0 until rawConvs.length()) {
                val item = rawConvs.opt(i)
                val msgs = when (item) {
                    is JSONObject -> parseMessages(item.optJSONArray("messages"))
                    is JSONArray -> parseMessages(item)
                    else -> emptyList()
                }
                if (msgs.isNotEmpty()) exampleConvs.add(msgs)
            }
        }

        // Public lorebooks
        val lorebooks = ArrayList<ZetaLorebook>()
        val rawLbs = plotData.optJSONArray("lorebooks")
        if (rawLbs != null) {
            for (i in 0 until rawLbs.length()) {
                val rlb = rawLbs.optJSONObject(i) ?: continue
                val rawItems = rlb.optJSONArray("items") ?: continue
                val items = ArrayList<ZetaLorebookItem>()
                for (j in 0 until rawItems.length()) {
                    val rit = rawItems.optJSONObject(j) ?: continue
                    val content = rit.nullableString("content")?.trim() ?: continue
                    if (content.isEmpty()) continue
                    val kwList = ArrayList<String>()
                    val rawKw = rit.opt("keywords")
                    when (rawKw) {
                        is JSONArray -> {
                            for (k in 0 until rawKw.length()) {
                                val kw = rawKw.optString(k, "").trim()
                                if (kw.isNotEmpty() && kw != "null") kwList.add(kw)
                            }
                        }
                        is String -> {
                            rawKw.split(",").map { it.trim() }.filter { it.isNotEmpty() }.forEach { kwList.add(it) }
                        }
                    }
                    val seq = if (rit.has("sequence") && !rit.isNull("sequence")) rit.optInt("sequence", j) else j
                    items.add(
                        ZetaLorebookItem(
                            id = rit.nullableString("id") ?: j.toString(),
                            name = rit.nullableString("name")?.trim()?.ifEmpty { "Entry ${j + 1}" } ?: "Entry ${j + 1}",
                            keywords = kwList,
                            content = content,
                            sequence = seq,
                            blacklisted = rit.optBoolean("blacklisted", false),
                        )
                    )
                }
                items.sortBy { it.sequence }
                val lbCreator = rlb.optJSONObject("creator")?.nullableString("username")?.trim() ?: ""
                lorebooks.add(
                    ZetaLorebook(
                        id = rlb.nullableString("id") ?: "",
                        title = rlb.nullableString("title")?.trim()?.ifEmpty { "Untitled Lorebook" } ?: "Untitled Lorebook",
                        description = rlb.nullableString("description")?.trim() ?: "",
                        creatorUsername = lbCreator,
                        isSharingEnabled = rlb.optBoolean("isSharingEnabled", true),
                        blacklisted = rlb.optBoolean("blacklisted", false),
                        items = items,
                    )
                )
            }
        }

        val creator = plotData.optJSONObject("creator")
        val coverUrl = if (plotData.optBoolean("isProfileImageDeletedByAbusing", false)) {
            null
        } else {
            val rawImg = plotData.nullableString("imageUrl") ?: fallback["image"]
            if (rawImg != null && rawImg.startsWith("https://")) rawImg else null
        }

        val hashtags = LinkedHashSet<String>()
        val rawTags = plotData.optJSONArray("hashtags")
        if (rawTags != null) {
            for (i in 0 until rawTags.length()) {
                val t = rawTags.optString(i, "").trim()
                if (t.isNotEmpty() && t != "null") hashtags.add(t)
            }
        }

        val longDesc = if (isLongPublic) plotData.nullableString("longDescription")?.trim() ?: "" else ""

        return ZetaPlot(
            plotId = plotId,
            sourceUrl = effectiveUrl,
            name = plotData.nullableString("name")?.trim()
                ?: fallback["name"]?.trim()
                ?: "Untitled",
            shortDescription = plotData.nullableString("shortDescription")?.trim() ?: "",
            longDescription = longDesc,
            aboutTexts = aboutTexts,
            characters = charMap.values.toList(),
            chatProfiles = chatProfiles,
            intros = intros,
            exampleConversations = exampleConvs,
            lorebooks = lorebooks,
            creatorName = creator?.nullableString("nickname")?.trim() ?: fallback["author_name"]?.trim() ?: "",
            creatorUsername = creator?.nullableString("username")?.trim() ?: fallback["author_username"]?.trim() ?: "",
            creatorComment = plotData.nullableString("creatorComment")?.trim() ?: "",
            hashtags = hashtags.toList(),
            coverImageUrl = coverUrl,
            initialRoomImageUrl = plotData.nullableString("initialRoomImageUrl"),
            language = plotData.nullableString("language")?.trim() ?: "",
            createdAt = plotData.nullableString("createdAt"),
            updatedAt = plotData.nullableString("updatedAt"),
            publicFlags = mapOf(
                "isLongDescriptionPublic" to isLongPublic,
                "isAboutPublic" to isAboutPublic,
                "isExampleConversationPublic" to isExamplePublic,
            ),
        )
    }
}

internal fun JSONObject.nullableString(key: String): String? {
    if (!has(key) || isNull(key)) return null
    return opt(key) as? String
}
