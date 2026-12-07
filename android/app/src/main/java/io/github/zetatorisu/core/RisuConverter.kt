package io.github.zetatorisu.core

import org.json.JSONArray
import org.json.JSONObject
import java.util.Calendar
import java.util.TimeZone

/**
 * Convert parsed public Zeta plot data into RisuNest & RisuAI compatible
 * Character Card V3 / V2 and native Risu Lorebook JSON objects.
 */
object RisuConverter {

    const val RISU_FOLDER_PREFIX = "\uf000folder:"
    private val GUEST_PLACEHOLDER_RE = Regex("""(?<![A-Za-z0-9_])Guest(?![A-Za-z0-9_])""")
    private val ISO_DATE_RE = Regex(
        """^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(?:Z|([+-])(\d{2}):?(\d{2}))?$"""
    )

    private fun applyPlaceholder(text: String, replaceGuest: Boolean): String {
        if (!replaceGuest || text.isEmpty()) return text
        return GUEST_PLACEHOLDER_RE.replace(text, "{{user}}")
    }

    /** API 24+ compatible ISO-8601 UTC timestamp parser (avoids java.time API 26 requirement). */
    fun isoToUnixSeconds(isoStr: String?): Long? {
        if (isoStr.isNullOrBlank()) return null
        val m = ISO_DATE_RE.matchEntire(isoStr.trim()) ?: return null
        val cal = Calendar.getInstance(TimeZone.getTimeZone("UTC")).apply {
            clear()
            set(
                m.groupValues[1].toInt(),
                m.groupValues[2].toInt() - 1,
                m.groupValues[3].toInt(),
                m.groupValues[4].toInt(),
                m.groupValues[5].toInt(),
                m.groupValues[6].toInt(),
            )
        }
        var secs = cal.timeInMillis / 1000L
        val sign = m.groupValues[7]
        if (sign.isNotEmpty()) {
            val tzH = m.groupValues[8].toIntOrNull() ?: 0
            val tzM = m.groupValues[9].toIntOrNull() ?: 0
            val offsetSec = (tzH * 3600L) + (tzM * 60L)
            secs = if (sign == "+") secs - offsetSec else secs + offsetSec
        }
        return secs
    }

    private fun buildSpeakerLookup(plot: ZetaPlot): Map<String, String> =
        plot.characters.filter { it.id.isNotEmpty() }.associate { it.id to it.name }

    private fun formatIntro(
        intro: ZetaIntro,
        speakerLookup: Map<String, String>,
        replaceGuest: Boolean,
    ): String {
        val msgs = intro.messages
        if (msgs.isEmpty()) return ""
        val hasUserTurn = msgs.any { it.senderType == "USER" }
        val botSpeakers = msgs
            .filter { it.senderType != "USER" && it.senderId != "_NARRATOR_" }
            .mapNotNull { (it.speakerName ?: speakerLookup[it.senderId ?: ""]).takeIf { s -> !s.isNullOrEmpty() } }
            .toSet()
        val multiSpeaker = hasUserTurn || botSpeakers.size > 1

        return msgs.joinToString("\n\n") { msg ->
            val content = applyPlaceholder(msg.content, replaceGuest)
            if (!multiSpeaker) {
                content
            } else if (msg.senderType == "USER") {
                "**{{user}}**:\n$content"
            } else if (msg.senderId == "_NARRATOR_") {
                content
            } else {
                val speaker = msg.speakerName ?: speakerLookup[msg.senderId ?: ""] ?: ""
                if (speaker.isNotEmpty()) "**$speaker**:\n$content" else content
            }
        }.trim()
    }

    private fun formatExampleConversations(
        conversations: List<List<ZetaIntroMessage>>,
        speakerLookup: Map<String, String>,
        replaceGuest: Boolean,
    ): String {
        if (conversations.isEmpty()) return ""
        return conversations.joinToString("\n\n") { conv ->
            val lines = ArrayList<String>(conv.size + 1)
            lines.add("<START>")
            for (msg in conv) {
                val content = applyPlaceholder(msg.content, replaceGuest)
                val line = when {
                    msg.senderType == "USER" -> "{{user}}: $content"
                    msg.senderId == "_NARRATOR_" -> content
                    else -> {
                        val speaker = msg.speakerName ?: speakerLookup[msg.senderId ?: ""] ?: "{{char}}"
                        "$speaker: $content"
                    }
                }
                lines.add(line)
            }
            lines.joinToString("\n")
        }
    }

    private fun selectLorebooks(plot: ZetaPlot, options: ConvertOptions): List<ZetaLorebook> {
        if (!options.includeLorebooks) return emptyList()
        return plot.lorebooks.filter { lb ->
            if (lb.blacklisted && !options.includeBlacklistedItems) return@filter false
            if (options.sharedLorebooksOnly && !lb.isSharingEnabled) return@filter false
            if (options.selectedLorebookIds != null && lb.id !in options.selectedLorebookIds) return@filter false
            filteredItems(lb, options).isNotEmpty()
        }
    }

    private fun filteredItems(lb: ZetaLorebook, options: ConvertOptions): List<ZetaLorebookItem> =
        lb.items.filter { !it.blacklisted || options.includeBlacklistedItems }

    fun buildCharacterBook(plot: ZetaPlot, options: ConvertOptions = ConvertOptions()): JSONObject? {
        val lorebooks = selectLorebooks(plot, options)
        if (lorebooks.isEmpty()) return null
        val useFolders = options.groupLorebooksInFolders && lorebooks.size > 1
        val entries = JSONArray()
        var order = 0

        for ((lbIdx, lb) in lorebooks.withIndex()) {
            val items = filteredItems(lb, options)
            var folderKey: String? = null
            if (useFolders) {
                val folderId = lb.id.ifEmpty { "zeta-lb-${lbIdx + 1}" }
                folderKey = "$RISU_FOLDER_PREFIX$folderId"
                entries.put(
                    JSONObject().apply {
                        put("id", order)
                        put("keys", JSONArray().put(folderKey))
                        put("secondary_keys", JSONArray())
                        put("comment", lb.title)
                        put("name", lb.title)
                        put("content", "")
                        put("constant", false)
                        put("selective", false)
                        put("insertion_order", order)
                        put("enabled", true)
                        put("position", "before_char")
                        put("use_regex", false)
                        put("case_sensitive", false)
                        put("priority", 10)
                        put("mode", "folder")
                        put(
                            "extensions",
                            JSONObject()
                                .put("risu_case_sensitive", false)
                                .put("zeta_lorebook_id", lb.id)
                        )
                    }
                )
                order++
            }

            for (item in items) {
                val keys = item.keywords.map { applyPlaceholder(it, options.replaceGuestPlaceholder) }
                val content = applyPlaceholder(item.content, options.replaceGuestPlaceholder)
                val entryName = if (useFolders || lorebooks.size == 1) item.name else "[${lb.title}] ${item.name}"
                val entry = JSONObject().apply {
                    put("id", order)
                    put("keys", JSONArray(keys))
                    put("secondary_keys", JSONArray())
                    put("comment", entryName)
                    put("name", entryName)
                    put("content", content)
                    put("constant", keys.isEmpty())
                    put("selective", false)
                    put("insertion_order", order)
                    put("enabled", true)
                    put("position", "before_char")
                    put("use_regex", false)
                    put("case_sensitive", false)
                    put("priority", 10)
                    put("mode", "normal")
                    put(
                        "extensions",
                        JSONObject()
                            .put("risu_case_sensitive", false)
                            .put("zeta_lorebook_id", lb.id)
                            .put("zeta_lorebook_title", lb.title)
                            .put("zeta_item_id", item.id)
                    )
                    if (folderKey != null) put("folder", folderKey)
                }
                entries.put(entry)
                order++
            }
        }

        if (entries.length() == 0) return null
        return JSONObject().apply {
            put("name", "${plot.name} - Lorebook")
            put("description", "Converted from public Zeta lorebooks: ${lorebooks.joinToString(", ") { it.title }}")
            put("scan_depth", 4)
            put("token_budget", 1024)
            put("recursive_scanning", false)
            put("extensions", JSONObject().put("risu_fullWordMatching", false))
            put("entries", entries)
        }
    }

    /** Native RisuAI & RisuNest standalone lorebook JSON (`{"type":"risu","ver":1,"data":[...]}`). */
    fun buildRisuNativeLorebook(plot: ZetaPlot, options: ConvertOptions = ConvertOptions()): JSONObject {
        val lorebooks = selectLorebooks(plot, options)
        val useFolders = options.groupLorebooksInFolders && lorebooks.size > 1
        val data = JSONArray()
        var order = 0

        for ((lbIdx, lb) in lorebooks.withIndex()) {
            val items = filteredItems(lb, options)
            var folderKey: String? = null
            if (useFolders) {
                val folderId = lb.id.ifEmpty { "zeta-lb-${lbIdx + 1}" }
                folderKey = "$RISU_FOLDER_PREFIX$folderId"
                data.put(
                    JSONObject().apply {
                        put("key", folderKey)
                        put("secondkey", "")
                        put("insertorder", order)
                        put("comment", lb.title)
                        put("content", "")
                        put("mode", "folder")
                        put("alwaysActive", false)
                        put("selective", false)
                        put("useRegex", false)
                        put("extentions", JSONObject().put("risu_case_sensitive", false))
                    }
                )
                order++
            }

            for (item in items) {
                val keys = item.keywords.map { applyPlaceholder(it, options.replaceGuestPlaceholder) }
                val content = applyPlaceholder(item.content, options.replaceGuestPlaceholder)
                val comment = if (useFolders || lorebooks.size == 1) item.name else "[${lb.title}] ${item.name}"
                data.put(
                    JSONObject().apply {
                        put("key", keys.joinToString(", "))
                        put("secondkey", "")
                        put("insertorder", order)
                        put("comment", comment)
                        put("content", content)
                        put("mode", "normal")
                        put("alwaysActive", keys.isEmpty())
                        put("selective", false)
                        put("useRegex", false)
                        put(
                            "extentions",
                            JSONObject()
                                .put("risu_case_sensitive", false)
                                .put("zeta_lorebook_id", lb.id)
                                .put("zeta_lorebook_title", lb.title)
                                .put("zeta_item_id", item.id)
                        )
                        if (folderKey != null) put("folder", folderKey)
                    }
                )
                order++
            }
        }

        return JSONObject().apply {
            put("type", "risu")
            put("ver", 1)
            put("data", data)
        }
    }

    private fun buildDescription(plot: ZetaPlot, options: ConvertOptions): String {
        val sections = ArrayList<String>()
        val rg = options.replaceGuestPlaceholder

        if (plot.shortDescription.isNotEmpty()) {
            sections.add("# 개요\n${applyPlaceholder(plot.shortDescription, rg)}")
        }
        if (plot.aboutTexts.isNotEmpty()) {
            val combined = plot.aboutTexts.joinToString("\n\n") { applyPlaceholder(it, rg) }
            sections.add("# 세계관 및 배경\n$combined")
        } else if (plot.longDescription.isNotEmpty()) {
            sections.add("# 세계관 및 배경\n${applyPlaceholder(plot.longDescription, rg)}")
        }

        if (plot.characters.isNotEmpty()) {
            val charBlocks = plot.characters.map { ch ->
                if (ch.description.isNotEmpty()) "## ${ch.name}\n${applyPlaceholder(ch.description, rg)}"
                else "## ${ch.name}"
            }
            sections.add("# 등장인물\n" + charBlocks.joinToString("\n\n"))
        }

        if (options.includeChatProfiles && plot.chatProfiles.isNotEmpty()) {
            val personaBlocks = ArrayList<String>()
            plot.chatProfiles.forEachIndexed { idx, cp ->
                val parts = ArrayList<String>()
                if (cp.summary.isNotEmpty()) parts.add(applyPlaceholder(cp.summary, rg))
                if (cp.description.isNotEmpty()) parts.add(applyPlaceholder(cp.description, rg))
                if (parts.isNotEmpty()) {
                    val label = if (plot.chatProfiles.size > 1) "${cp.name} (옵션 ${idx + 1})" else cp.name
                    personaBlocks.add("### $label\n" + parts.joinToString("\n"))
                }
            }
            if (personaBlocks.isNotEmpty()) {
                sections.add("# 추천 유저 페르소나 ({{user}})\n" + personaBlocks.joinToString("\n\n"))
            }
        }

        return sections.joinToString("\n\n---\n\n").trim()
    }

    private fun buildCreatorNotes(plot: ZetaPlot): String {
        val lines = ArrayList<String>()
        if (plot.creatorComment.isNotEmpty()) {
            lines.add(plot.creatorComment)
            lines.add("")
        }
        val creatorLabel = when {
            plot.creatorName.isNotEmpty() && plot.creatorUsername.isNotEmpty() ->
                "${plot.creatorName} (@${plot.creatorUsername})"
            plot.creatorName.isNotEmpty() -> plot.creatorName
            plot.creatorUsername.isNotEmpty() -> "@${plot.creatorUsername}"
            else -> ""
        }
        if (creatorLabel.isNotEmpty()) lines.add("Original Creator: $creatorLabel")
        if (plot.sourceUrl.isNotEmpty()) lines.add("Source URL: ${plot.sourceUrl}")

        if (plot.publicFlags.isNotEmpty()) {
            val f = plot.publicFlags
            lines.add(
                "Public Fields Imported: " +
                    "소개글(about): ${if (f["isAboutPublic"] == true) "공개" else "비공개/없음"}, " +
                    "상세설명(longDescription): ${if (f["isLongDescriptionPublic"] == true) "공개" else "비공개/없음"}, " +
                    "예시대화: ${if (f["isExampleConversationPublic"] == true) "공개" else "비공개"}"
            )
        }
        lines.add(
            "\n[Notice] Converted from publicly visible Zeta page content only. " +
                "Please respect the original creator's copyright and do not redistribute without permission."
        )
        return lines.joinToString("\n").trim()
    }

    fun buildCharacterCardV3(
        plot: ZetaPlot,
        options: ConvertOptions = ConvertOptions(),
        assets: JSONArray? = null,
    ): JSONObject {
        val speakerLookup = buildSpeakerLookup(plot)
        val greetings = plot.intros
            .map { formatIntro(it, speakerLookup, options.replaceGuestPlaceholder) }
            .filter { it.isNotEmpty() }
        val firstMes = greetings.firstOrNull() ?: ""
        val altGreetings = if (greetings.size > 1) greetings.drop(1) else emptyList()
        val mesExample = formatExampleConversations(
            plot.exampleConversations,
            speakerLookup,
            options.replaceGuestPlaceholder,
        )

        val creatorStr = when {
            plot.creatorName.isNotEmpty() && plot.creatorUsername.isNotEmpty() && plot.creatorName != plot.creatorUsername ->
                "${plot.creatorName} (@${plot.creatorUsername})"
            plot.creatorName.isNotEmpty() -> plot.creatorName
            plot.creatorUsername.isNotEmpty() -> "@${plot.creatorUsername}"
            else -> ""
        }

        val defaultAssets = assets ?: JSONArray().put(
            JSONObject()
                .put("type", "icon")
                .put("uri", "ccdefault:")
                .put("name", "main")
                .put("ext", "png")
        )

        val data = JSONObject().apply {
            put("name", plot.name)
            put("description", buildDescription(plot, options))
            put("personality", "")
            put("scenario", applyPlaceholder(plot.shortDescription, options.replaceGuestPlaceholder))
            put("first_mes", firstMes)
            put("mes_example", mesExample)
            put("creator_notes", buildCreatorNotes(plot))
            put("system_prompt", "")
            put("post_history_instructions", "")
            put("alternate_greetings", JSONArray(altGreetings))
            put("tags", JSONArray(plot.hashtags))
            put("creator", creatorStr)
            put("character_version", "1.0")
            put(
                "extensions",
                JSONObject().put(
                    "zeta_to_risu",
                    JSONObject()
                        .put("plot_id", plot.plotId)
                        .put("source_url", plot.sourceUrl)
                        .put("language", plot.language)
                        .put("public_flags", JSONObject(plot.publicFlags))
                )
            )
            put("nickname", if (plot.characters.size == 1) plot.characters[0].name else "")
            put("group_only_greetings", JSONArray())
            put("source", if (plot.sourceUrl.isNotEmpty()) JSONArray().put(plot.sourceUrl) else JSONArray())
            put("assets", defaultAssets)

            val book = buildCharacterBook(plot, options)
            if (book != null) put("character_book", book)
            isoToUnixSeconds(plot.createdAt)?.let { put("creation_date", it) }
            isoToUnixSeconds(plot.updatedAt)?.let { put("modification_date", it) }
        }

        return JSONObject().apply {
            put("spec", "chara_card_v3")
            put("spec_version", "3.0")
            put("data", data)
        }
    }

    fun buildCharacterCardV2Backfill(cardV3: JSONObject): JSONObject {
        val v3Data = cardV3.getJSONObject("data")
        val v2Data = JSONObject().apply {
            put("name", v3Data.optString("name", ""))
            put("description", v3Data.optString("description", ""))
            put("personality", v3Data.optString("personality", ""))
            put("scenario", v3Data.optString("scenario", ""))
            put("first_mes", v3Data.optString("first_mes", ""))
            put("mes_example", v3Data.optString("mes_example", ""))
            put("creator_notes", v3Data.optString("creator_notes", ""))
            put("system_prompt", v3Data.optString("system_prompt", ""))
            put("post_history_instructions", v3Data.optString("post_history_instructions", ""))
            put("alternate_greetings", JSONArray(v3Data.optJSONArray("alternate_greetings")?.toString() ?: "[]"))
            put("tags", JSONArray(v3Data.optJSONArray("tags")?.toString() ?: "[]"))
            put("creator", v3Data.optString("creator", ""))
            put("character_version", v3Data.optString("character_version", "1.0"))
            put("extensions", JSONObject(v3Data.optJSONObject("extensions")?.toString() ?: "{}"))
            v3Data.optJSONObject("character_book")?.let {
                put("character_book", JSONObject(it.toString()))
            }
        }
        return JSONObject().apply {
            put("spec", "chara_card_v2")
            put("spec_version", "2.0")
            put("data", v2Data)
        }
    }

    fun buildPreviewText(plot: ZetaPlot, replaceGuest: Boolean = false): String {
        val card = buildCharacterCardV3(
            plot,
            ConvertOptions(
                includeLorebooks = false,
                includeChatProfiles = true,
                replaceGuestPlaceholder = replaceGuest,
            ),
        )
        val d = card.getJSONObject("data")
        val parts = ArrayList<String>()
        val desc = d.optString("description", "")
        if (desc.isNotEmpty()) parts.add(desc)
        val first = d.optString("first_mes", "")
        if (first.isNotEmpty()) parts.add("========== 첫 인트로 (first_mes) ==========\n$first")
        val alts = d.optJSONArray("alternate_greetings")
        if (alts != null && alts.length() > 0) parts.add("(추가 대체 인트로 ${alts.length()}개 포함)")
        return parts.joinToString("\n\n").trim().ifEmpty { "(공개된 상세 설명이 없습니다)" }
    }
}
