package io.github.zetatorisu.core

import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.DataOutputStream
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.zip.CRC32
import java.util.zip.Deflater
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/**
 * Pure-Kotlin exporters for RisuNest & RisuAI compatible files:
 * `.charx`, `.png` (ccv3 + chara tEXt), `.card.v3.json`, and `.lorebook.json` (`type: "risu"`).
 */
object RisuExporter {

    private val PNG_SIGNATURE = byteArrayOf(
        0x89.toByte(), 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A
    )
    private val UNSAFE_FILENAME_RE = Regex("""[<>:"/\\|?*\u0000-\u001f]+""")
    private const val BASE64_TABLE = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"

    fun sanitizeFilename(name: String?, fallback: String = "zeta_character"): String {
        val cleaned = UNSAFE_FILENAME_RE.replace((name ?: "").trim(), "_").trim('.', ' ')
        return if (cleaned.isEmpty()) fallback else cleaned.take(100)
    }

    fun detectImageExt(data: ByteArray): String? {
        if (data.size >= 8 && data.copyOfRange(0, 8).contentEquals(PNG_SIGNATURE)) return "png"
        if (data.size >= 3 && data[0] == 0xFF.toByte() && data[1] == 0xD8.toByte() && data[2] == 0xFF.toByte()) return "jpeg"
        if (data.size >= 12 &&
            String(data, 0, 4, Charsets.US_ASCII) == "RIFF" &&
            String(data, 8, 4, Charsets.US_ASCII) == "WEBP"
        ) return "webp"
        if (data.size >= 6) {
            val hdr = String(data, 0, 6, Charsets.US_ASCII)
            if (hdr == "GIF87a" || hdr == "GIF89a") return "gif"
        }
        if (data.size >= 16 &&
            String(data, 4, 4, Charsets.US_ASCII) == "ftyp" &&
            String(data, 8, 8, Charsets.US_ASCII).contains("avif")
        ) return "avif"
        return null
    }

    fun downloadPublicImage(
        url: String?,
        timeoutMs: Int = 15_000,
        maxBytes: Int = 15 * 1024 * 1024,
    ): Pair<ByteArray, String>? {
        if (url.isNullOrBlank()) return null
        val uri = try {
            URI(url)
        } catch (_: Exception) {
            return null
        }
        val host = uri.host?.lowercase() ?: return null
        if (uri.scheme?.lowercase() != "https" || (host != "zeta-ai.io" && !host.endsWith(".zeta-ai.io"))) {
            return null
        }

        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            instanceFollowRedirects = true
            connectTimeout = timeoutMs
            readTimeout = timeoutMs
            setRequestProperty("User-Agent", ZetaParser.DEFAULT_USER_AGENT)
            setRequestProperty("Accept", "image/*,*/*;q=0.8")
        }
        return try {
            if (conn.responseCode >= 400) return null
            val out = ByteArrayOutputStream()
            conn.inputStream.use { inp ->
                val buf = ByteArray(16_384)
                var total = 0
                while (true) {
                    val read = inp.read(buf)
                    if (read <= 0) break
                    total += read
                    if (total > maxBytes) return null
                    out.write(buf, 0, read)
                }
            }
            val bytes = out.toByteArray()
            val ext = detectImageExt(bytes) ?: return null
            bytes to ext
        } catch (_: Exception) {
            null
        } finally {
            conn.disconnect()
        }
    }

    /** Pure-Kotlin RFC 4648 Base64 encoder (API 24+ safe, zero Android framework dependency). */
    fun base64Encode(input: ByteArray): String {
        val sb = StringBuilder(((input.size + 2) / 3) * 4)
        var i = 0
        while (i < input.size) {
            val b0 = input[i].toInt() and 0xFF
            val hasB1 = i + 1 < input.size
            val hasB2 = i + 2 < input.size
            val b1 = if (hasB1) input[i + 1].toInt() and 0xFF else 0
            val b2 = if (hasB2) input[i + 2].toInt() and 0xFF else 0
            val triple = (b0 shl 16) or (b1 shl 8) or b2
            sb.append(BASE64_TABLE[(triple ushr 18) and 0x3F])
            sb.append(BASE64_TABLE[(triple ushr 12) and 0x3F])
            sb.append(if (hasB1) BASE64_TABLE[(triple ushr 6) and 0x3F] else '=')
            sb.append(if (hasB2) BASE64_TABLE[triple and 0x3F] else '=')
            i += 3
        }
        return sb.toString()
    }

    /** Pure-Kotlin Base64 decoder (used in PNG round-trip validation & tests). */
    fun base64Decode(input: String): ByteArray {
        val inv = IntArray(128) { -1 }
        for (idx in BASE64_TABLE.indices) inv[BASE64_TABLE[idx].code] = idx
        val cleaned = input.filter { !it.isWhitespace() }
        val out = ByteArrayOutputStream((cleaned.length * 3) / 4)
        var i = 0
        while (i + 3 < cleaned.length) {
            val c0 = inv[cleaned[i].code]
            val c1 = inv[cleaned[i + 1].code]
            val c2 = if (cleaned[i + 2] == '=') -1 else inv[cleaned[i + 2].code]
            val c3 = if (cleaned[i + 3] == '=') -1 else inv[cleaned[i + 3].code]
            out.write(((c0 shl 2) or (c1 ushr 4)) and 0xFF)
            if (c2 != -1) out.write((((c1 and 0x0F) shl 4) or (c2 ushr 2)) and 0xFF)
            if (c3 != -1) out.write((((c2 and 0x03) shl 6) or c3) and 0xFF)
            i += 4
        }
        return out.toByteArray()
    }

    private fun pngChunk(type: ByteArray, data: ByteArray): ByteArray {
        val crc = CRC32().apply {
            update(type)
            update(data)
        }.value
        val out = ByteArrayOutputStream(12 + data.size)
        DataOutputStream(out).use { dos ->
            dos.writeInt(data.size)
            dos.write(type)
            dos.write(data)
            dos.writeInt(crc.toInt())
        }
        return out.toByteArray()
    }

    private fun zlibCompress(data: ByteArray): ByteArray {
        val deflater = Deflater(Deflater.DEFAULT_COMPRESSION)
        deflater.setInput(data)
        deflater.finish()
        val out = ByteArrayOutputStream()
        val buf = ByteArray(8192)
        while (!deflater.finished()) {
            val n = deflater.deflate(buf)
            if (n > 0) out.write(buf, 0, n)
        }
        deflater.end()
        return out.toByteArray()
    }

    fun makePlaceholderPng(width: Int = 384, height: Int = 384): ByteArray {
        val ihdr = ByteBuffer.allocate(13).order(ByteOrder.BIG_ENDIAN).apply {
            putInt(width)
            putInt(height)
            put(8) // bit depth
            put(2) // color type RGB
            put(0)
            put(0)
            put(0)
        }.array()

        val rawRows = ByteArrayOutputStream(height * (1 + width * 3))
        for (y in 0 until height) {
            rawRows.write(0)
            val r = 34 + (y * 28) / maxOf(height, 1)
            val g = 38 + (y * 32) / maxOf(height, 1)
            val b = 62 + (y * 56) / maxOf(height, 1)
            for (x in 0 until width) {
                rawRows.write(r)
                rawRows.write(g)
                rawRows.write(b)
            }
        }
        val idat = zlibCompress(rawRows.toByteArray())
        val out = ByteArrayOutputStream()
        out.write(PNG_SIGNATURE)
        out.write(pngChunk("IHDR".toByteArray(Charsets.US_ASCII), ihdr))
        out.write(pngChunk("IDAT".toByteArray(Charsets.US_ASCII), idat))
        out.write(pngChunk("IEND".toByteArray(Charsets.US_ASCII), ByteArray(0)))
        return out.toByteArray()
    }

    fun injectPngTextChunks(pngBytes: ByteArray, textChunks: Map<String, String>): ByteArray {
        if (pngBytes.size < 8 || !pngBytes.copyOfRange(0, 8).contentEquals(PNG_SIGNATURE)) {
            throw IllegalArgumentException("유효한 PNG 파일이 아닙니다.")
        }
        val out = ByteArrayOutputStream(pngBytes.size + 4096)
        out.write(PNG_SIGNATURE)
        var pos = 8
        val n = pngBytes.size
        val keysToReplace = textChunks.keys.toSet()
        var inserted = false

        while (pos + 8 <= n) {
            val length = ByteBuffer.wrap(pngBytes, pos, 4).order(ByteOrder.BIG_ENDIAN).int
            val typeStr = String(pngBytes, pos + 4, 4, Charsets.US_ASCII)
            val dataStart = pos + 8
            val dataEnd = dataStart + length
            val crcEnd = dataEnd + 4
            if (length < 0 || crcEnd > n) {
                throw IllegalArgumentException("손상된 PNG 청크 구조입니다.")
            }

            if (typeStr == "tEXt") {
                var nul = dataStart
                while (nul < dataEnd && pngBytes[nul] != 0.toByte()) nul++
                if (nul < dataEnd) {
                    val key = String(pngBytes, dataStart, nul - dataStart, Charsets.ISO_8859_1)
                    if (key in keysToReplace) {
                        pos = crcEnd
                        continue
                    }
                }
            }

            if (typeStr == "IEND" && !inserted) {
                for ((k, v) in textChunks) {
                    val keyBytes = k.toByteArray(Charsets.ISO_8859_1)
                    val valBytes = v.toByteArray(Charsets.ISO_8859_1)
                    val payload = ByteArray(keyBytes.size + 1 + valBytes.size)
                    System.arraycopy(keyBytes, 0, payload, 0, keyBytes.size)
                    payload[keyBytes.size] = 0
                    System.arraycopy(valBytes, 0, payload, keyBytes.size + 1, valBytes.size)
                    out.write(pngChunk("tEXt".toByteArray(Charsets.US_ASCII), payload))
                }
                inserted = true
            }

            out.write(pngBytes, pos, crcEnd - pos)
            pos = crcEnd
        }

        if (!inserted) throw IllegalArgumentException("PNG에 IEND 청크가 없습니다.")
        return out.toByteArray()
    }

    fun readPngTextChunks(pngBytes: ByteArray): Map<String, String> {
        if (pngBytes.size < 8 || !pngBytes.copyOfRange(0, 8).contentEquals(PNG_SIGNATURE)) {
            throw IllegalArgumentException("유효한 PNG 파일이 아닙니다.")
        }
        val found = LinkedHashMap<String, String>()
        var pos = 8
        val n = pngBytes.size
        while (pos + 8 <= n) {
            val length = ByteBuffer.wrap(pngBytes, pos, 4).order(ByteOrder.BIG_ENDIAN).int
            val typeStr = String(pngBytes, pos + 4, 4, Charsets.US_ASCII)
            val dataStart = pos + 8
            val dataEnd = dataStart + length
            pos = dataEnd + 4
            if (typeStr == "tEXt" && dataEnd <= n) {
                var nul = dataStart
                while (nul < dataEnd && pngBytes[nul] != 0.toByte()) nul++
                if (nul < dataEnd) {
                    val key = String(pngBytes, dataStart, nul - dataStart, Charsets.ISO_8859_1)
                    val value = String(pngBytes, nul + 1, dataEnd - (nul + 1), Charsets.ISO_8859_1)
                    found[key] = value
                }
            }
        }
        return found
    }

    fun exportJsonBytes(plot: ZetaPlot, options: ExportOptions): ByteArray {
        val card = RisuConverter.buildCharacterCardV3(plot, options.convert)
        return (card.toString(2) + "\n").toByteArray(Charsets.UTF_8)
    }

    fun exportLorebookBytes(plot: ZetaPlot, options: ExportOptions): ByteArray {
        val lb = RisuConverter.buildRisuNativeLorebook(plot, options.convert)
        return (lb.toString(2) + "\n").toByteArray(Charsets.UTF_8)
    }

    fun exportCharxBytes(
        plot: ZetaPlot,
        options: ExportOptions,
        preloadedCover: Pair<ByteArray, String>? = null,
        imageDownloader: (String, Int) -> Pair<ByteArray, String>? = { u, t -> downloadPublicImage(u, t) },
    ): ByteArray {
        val assets = JSONArray()
        val filesToZip = ArrayList<Pair<String, ByteArray>>()

        if (options.includeImage && plot.coverImageUrl != null) {
            val downloaded = preloadedCover ?: imageDownloader(plot.coverImageUrl, options.imageTimeoutMs)
            if (downloaded != null) {
                val (imgBytes, ext) = downloaded
                val relPath = "assets/icon/images/main.$ext"
                filesToZip.add(relPath to imgBytes)
                assets.put(
                    JSONObject()
                        .put("type", "icon")
                        // CCv3 SPEC_V3.md & RisuNest charx.rs literally specify `embeded://` (single 'd')
                        .put("uri", "embeded://$relPath")
                        .put("name", "main")
                        .put("ext", ext)
                )
            }
        }

        if (options.includeImage && options.includeExtraImages) {
            val seen = HashSet<String>()
            plot.coverImageUrl?.let { seen.add(it) }
            var idx = 0
            for (ch in plot.characters) {
                val imgUrl = ch.imageUrl ?: continue
                if (!seen.add(imgUrl)) continue
                val downloaded = imageDownloader(imgUrl, options.imageTimeoutMs) ?: continue
                val (imgBytes, ext) = downloaded
                idx++
                val relPath = "assets/other/asset_$idx.$ext"
                filesToZip.add(relPath to imgBytes)
                assets.put(
                    JSONObject()
                        .put("type", "x-risu-asset")
                        .put("uri", "embeded://$relPath")
                        .put("name", ch.name.ifEmpty { "character_$idx" })
                        .put("ext", ext)
                )
            }
        }

        if (assets.length() == 0) {
            assets.put(
                JSONObject()
                    .put("type", "icon")
                    .put("uri", "ccdefault:")
                    .put("name", "main")
                    .put("ext", "png")
            )
        }

        val card = RisuConverter.buildCharacterCardV3(plot, options.convert, assets)
        val cardBytes = card.toString(2).toByteArray(Charsets.UTF_8)

        val buf = ByteArrayOutputStream()
        ZipOutputStream(buf).use { zos ->
            zos.putNextEntry(ZipEntry("card.json"))
            zos.write(cardBytes)
            zos.closeEntry()
            for ((relPath, blob) in filesToZip) {
                zos.putNextEntry(ZipEntry(relPath))
                zos.write(blob)
                zos.closeEntry()
            }
        }
        return buf.toByteArray()
    }

    fun exportPngBytes(
        plot: ZetaPlot,
        options: ExportOptions,
        preloadedCover: Pair<ByteArray, String>? = null,
        imageDownloader: (String, Int) -> Pair<ByteArray, String>? = { u, t -> downloadPublicImage(u, t) },
        convertToPng: ((ByteArray) -> ByteArray?)? = null,
    ): ByteArray {
        var basePng: ByteArray? = null
        if (options.includeImage && plot.coverImageUrl != null) {
            val downloaded = preloadedCover ?: imageDownloader(plot.coverImageUrl, options.imageTimeoutMs)
            if (downloaded != null) {
                val (imgBytes, ext) = downloaded
                basePng = if (ext == "png") imgBytes else convertToPng?.invoke(imgBytes)
            }
        }
        val finalBase = basePng ?: makePlaceholderPng()
        val cardV3 = RisuConverter.buildCharacterCardV3(plot, options.convert)
        val cardV2 = RisuConverter.buildCharacterCardV2Backfill(cardV3)

        val ccv3B64 = base64Encode(cardV3.toString().toByteArray(Charsets.UTF_8))
        val charaB64 = base64Encode(cardV2.toString().toByteArray(Charsets.UTF_8))
        return injectPngTextChunks(finalBase, linkedMapOf("ccv3" to ccv3B64, "chara" to charaB64))
    }
}
