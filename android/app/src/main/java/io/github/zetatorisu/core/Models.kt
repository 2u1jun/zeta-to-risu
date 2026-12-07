package io.github.zetatorisu.core

data class ZetaCharacter(
    val id: String,
    val name: String,
    val description: String = "",
    val imageUrl: String? = null,
)

data class ZetaChatProfile(
    val name: String,
    val summary: String = "",
    val description: String = "",
    val imageUrl: String? = null,
)

data class ZetaIntroMessage(
    val senderType: String, // "BOT" | "USER"
    val senderId: String?,
    val speakerName: String?,
    val content: String,
)

data class ZetaIntro(
    val id: String,
    val name: String? = null,
    val description: String? = null,
    val coverImageUrl: String? = null,
    val messages: List<ZetaIntroMessage> = emptyList(),
)

data class ZetaLorebookItem(
    val id: String,
    val name: String,
    val keywords: List<String>,
    val content: String,
    val sequence: Int = 0,
    val blacklisted: Boolean = false,
)

data class ZetaLorebook(
    val id: String,
    val title: String,
    val description: String = "",
    val creatorUsername: String = "",
    val isSharingEnabled: Boolean = true,
    val blacklisted: Boolean = false,
    val items: List<ZetaLorebookItem> = emptyList(),
)

data class ZetaPlot(
    val plotId: String,
    val sourceUrl: String,
    val name: String,
    val shortDescription: String = "",
    val longDescription: String = "",
    val aboutTexts: List<String> = emptyList(),
    val characters: List<ZetaCharacter> = emptyList(),
    val chatProfiles: List<ZetaChatProfile> = emptyList(),
    val intros: List<ZetaIntro> = emptyList(),
    val exampleConversations: List<List<ZetaIntroMessage>> = emptyList(),
    val lorebooks: List<ZetaLorebook> = emptyList(),
    val creatorName: String = "",
    val creatorUsername: String = "",
    val creatorComment: String = "",
    val hashtags: List<String> = emptyList(),
    val coverImageUrl: String? = null,
    val initialRoomImageUrl: String? = null,
    val language: String = "",
    val createdAt: String? = null,
    val updatedAt: String? = null,
    val publicFlags: Map<String, Boolean> = emptyMap(),
)

data class ConvertOptions(
    val includeLorebooks: Boolean = true,
    val sharedLorebooksOnly: Boolean = false,
    val selectedLorebookIds: Set<String>? = null,
    val includeBlacklistedItems: Boolean = false,
    val includeChatProfiles: Boolean = true,
    val replaceGuestPlaceholder: Boolean = false,
    val groupLorebooksInFolders: Boolean = true,
)

data class ExportOptions(
    val convert: ConvertOptions = ConvertOptions(),
    val includeImage: Boolean = true,
    val includeExtraImages: Boolean = false,
    val imageTimeoutMs: Int = 15_000,
)

class ZetaParseException(message: String, cause: Throwable? = null) : IllegalArgumentException(message, cause)
