package io.github.zetatorisu.ui

import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.CheckBox
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.widget.NestedScrollView
import com.google.android.material.button.MaterialButton
import io.github.zetatorisu.BuildConfig
import io.github.zetatorisu.R
import io.github.zetatorisu.core.ConvertOptions
import io.github.zetatorisu.core.ExportOptions
import io.github.zetatorisu.core.RisuConverter
import io.github.zetatorisu.core.RisuExporter
import io.github.zetatorisu.core.ZetaParseException
import io.github.zetatorisu.core.ZetaParser
import io.github.zetatorisu.core.ZetaPlot
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream

class MainActivity : AppCompatActivity() {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    private lateinit var etUrl: EditText
    private lateinit var btnPaste: MaterialButton
    private lateinit var btnFetch: MaterialButton
    private lateinit var progressBar: ProgressBar
    private lateinit var tvStatus: TextView
    private lateinit var tvRisuNestBadge: TextView
    private lateinit var resultSection: LinearLayout
    private lateinit var ivCover: ImageView
    private lateinit var tvPlotName: TextView
    private lateinit var tvPlotMeta: TextView
    private lateinit var tvPlotShortDesc: TextView
    private lateinit var tvPublicFlags: TextView
    private lateinit var tvTags: TextView
    private lateinit var btnTogglePreview: MaterialButton
    private lateinit var tvPreviewBody: TextView
    private lateinit var tvLorebooksHeader: TextView
    private lateinit var lorebookContainer: LinearLayout

    private lateinit var cbChatProfiles: CheckBox
    private lateinit var cbFolderLbs: CheckBox
    private lateinit var cbReplaceGuest: CheckBox
    private lateinit var cbIncludeImage: CheckBox
    private lateinit var cbExtraImages: CheckBox
    private lateinit var cbLegalAck: CheckBox

    private lateinit var btnOpenRisuNestCharx: MaterialButton
    private lateinit var btnSendRisuNestPng: MaterialButton
    private lateinit var btnSaveCharx: MaterialButton
    private lateinit var btnSavePng: MaterialButton
    private lateinit var btnSaveJson: MaterialButton
    private lateinit var btnSaveLorebook: MaterialButton

    private val exportButtons = ArrayList<MaterialButton>()
    private val lorebookCheckboxes = LinkedHashMap<String, CheckBox>()

    private var currentPlot: ZetaPlot? = null
    private var preloadedCover: Pair<ByteArray, String>? = null
    private var isBusy = false
    private var previewExpanded = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        val rootContainer = findViewById<LinearLayout>(R.id.rootContainer)
        val basePad = (16 * resources.displayMetrics.density).toInt()
        ViewCompat.setOnApplyWindowInsetsListener(findViewById<NestedScrollView>(R.id.rootScroll)) { _, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            rootContainer.setPadding(
                basePad + bars.left,
                basePad + bars.top,
                basePad + bars.right,
                basePad + bars.bottom,
            )
            insets
        }

        findViewById<TextView>(R.id.tvAppTitle).text = "zeta-to-risu v${BuildConfig.VERSION_NAME}"
        tvRisuNestBadge = findViewById(R.id.tvRisuNestBadge)
        etUrl = findViewById(R.id.etUrl)
        btnPaste = findViewById(R.id.btnPaste)
        btnFetch = findViewById(R.id.btnFetch)
        progressBar = findViewById(R.id.progressBar)
        tvStatus = findViewById(R.id.tvStatus)
        resultSection = findViewById(R.id.resultSection)
        ivCover = findViewById(R.id.ivCover)
        tvPlotName = findViewById(R.id.tvPlotName)
        tvPlotMeta = findViewById(R.id.tvPlotMeta)
        tvPlotShortDesc = findViewById(R.id.tvPlotShortDesc)
        tvPublicFlags = findViewById(R.id.tvPublicFlags)
        tvTags = findViewById(R.id.tvTags)
        btnTogglePreview = findViewById(R.id.btnTogglePreview)
        tvPreviewBody = findViewById(R.id.tvPreviewBody)
        tvLorebooksHeader = findViewById(R.id.tvLorebooksHeader)
        lorebookContainer = findViewById(R.id.lorebookContainer)

        cbChatProfiles = findViewById(R.id.cbChatProfiles)
        cbFolderLbs = findViewById(R.id.cbFolderLbs)
        cbReplaceGuest = findViewById(R.id.cbReplaceGuest)
        cbIncludeImage = findViewById(R.id.cbIncludeImage)
        cbExtraImages = findViewById(R.id.cbExtraImages)
        cbLegalAck = findViewById(R.id.cbLegalAck)

        btnOpenRisuNestCharx = findViewById(R.id.btnOpenRisuNestCharx)
        btnSendRisuNestPng = findViewById(R.id.btnSendRisuNestPng)
        btnSaveCharx = findViewById(R.id.btnSaveCharx)
        btnSavePng = findViewById(R.id.btnSavePng)
        btnSaveJson = findViewById(R.id.btnSaveJson)
        btnSaveLorebook = findViewById(R.id.btnSaveLorebook)

        exportButtons.addAll(
            listOf(
                btnOpenRisuNestCharx,
                btnSendRisuNestPng,
                btnSaveCharx,
                btnSavePng,
                btnSaveJson,
                btnSaveLorebook,
            )
        )

        refreshRisuNestBadge()
        bindListeners()
        handleIncomingIntent(intent)
    }

    override fun onResume() {
        super.onResume()
        refreshRisuNestBadge()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIncomingIntent(intent)
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }

    private fun refreshRisuNestBadge() {
        val installed = RisuNestBridge.isRisuNestInstalled(this)
        if (installed) {
            tvRisuNestBadge.text = "RisuNest 모바일 감지됨 ✓"
            tvRisuNestBadge.setTextColor(ContextCompat.getColor(this, R.color.ok_green))
        } else {
            tvRisuNestBadge.text = "RisuNest 미설치 (저장 가능)"
            tvRisuNestBadge.setTextColor(ContextCompat.getColor(this, R.color.text_muted))
        }
    }

    private fun handleIncomingIntent(intent: Intent?) {
        if (intent?.action == Intent.ACTION_SEND && intent.type == "text/plain") {
            val shared = intent.getStringExtra(Intent.EXTRA_TEXT)
            val extracted = ZetaParser.extractFirstZetaUrl(shared)
            if (extracted != null) {
                etUrl.setText(extracted)
                fetchPlot(extracted)
            } else if (!shared.isNullOrBlank()) {
                etUrl.setText(shared.trim())
                setStatus("공유된 텍스트에서 제타 공개 URL을 찾지 못했습니다.", isError = true)
            }
        }
    }

    private fun bindListeners() {
        btnPaste.setOnClickListener {
            val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            val clipText = cm.primaryClip?.getItemAt(0)?.coerceToText(this)?.toString()?.trim()
            if (clipText.isNullOrEmpty()) {
                Toast.makeText(this, "클립보드가 비어 있습니다.", Toast.LENGTH_SHORT).show()
            } else {
                val extracted = ZetaParser.extractFirstZetaUrl(clipText) ?: clipText
                etUrl.setText(extracted)
            }
        }

        btnFetch.setOnClickListener {
            val raw = etUrl.text?.toString()?.trim() ?: ""
            val url = ZetaParser.extractFirstZetaUrl(raw) ?: raw
            fetchPlot(url)
        }

        etUrl.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_GO || actionId == EditorInfo.IME_ACTION_DONE) {
                btnFetch.performClick()
                true
            } else {
                false
            }
        }

        btnTogglePreview.setOnClickListener {
            previewExpanded = !previewExpanded
            tvPreviewBody.visibility = if (previewExpanded) View.VISIBLE else View.GONE
            btnTogglePreview.text = if (previewExpanded) {
                "공개 설명·인트로 미리보기 접기 ▴"
            } else {
                "공개 설명·인트로 미리보기 펼치기 ▾"
            }
        }

        findViewById<MaterialButton>(R.id.btnLbAll).setOnClickListener {
            lorebookCheckboxes.values.forEach { it.isChecked = true }
        }
        findViewById<MaterialButton>(R.id.btnLbNone).setOnClickListener {
            lorebookCheckboxes.values.forEach { it.isChecked = false }
        }
        findViewById<MaterialButton>(R.id.btnLbShared).setOnClickListener {
            val plot = currentPlot ?: return@setOnClickListener
            for (lb in plot.lorebooks) {
                lorebookCheckboxes[lb.id]?.isChecked = lb.isSharingEnabled && !lb.blacklisted
            }
        }

        cbReplaceGuest.setOnCheckedChangeListener { _, _ ->
            currentPlot?.let { tvPreviewBody.text = RisuConverter.buildPreviewText(it, cbReplaceGuest.isChecked) }
        }

        cbLegalAck.setOnCheckedChangeListener { _, _ -> syncButtons() }

        btnOpenRisuNestCharx.setOnClickListener { runExport(ExportAction.OPEN_RISUNEST_CHARX) }
        btnSendRisuNestPng.setOnClickListener { runExport(ExportAction.SEND_RISUNEST_PNG) }
        btnSaveCharx.setOnClickListener { runExport(ExportAction.SAVE_CHARX) }
        btnSavePng.setOnClickListener { runExport(ExportAction.SAVE_PNG) }
        btnSaveJson.setOnClickListener { runExport(ExportAction.SAVE_JSON) }
        btnSaveLorebook.setOnClickListener { runExport(ExportAction.SAVE_LOREBOOK) }
    }

    private fun setStatus(msg: String, isError: Boolean = false, isSuccess: Boolean = false) {
        tvStatus.text = msg
        val colorRes = when {
            isError -> R.color.err_red
            isSuccess -> R.color.ok_green
            else -> R.color.text_muted
        }
        tvStatus.setTextColor(ContextCompat.getColor(this, colorRes))
    }

    private fun setBusy(busy: Boolean, msg: String? = null) {
        isBusy = busy
        progressBar.visibility = if (busy) View.VISIBLE else View.GONE
        if (msg != null) setStatus(msg)
        syncButtons()
    }

    private fun syncButtons() {
        btnFetch.isEnabled = !isBusy
        val canExport = currentPlot != null && cbLegalAck.isChecked && !isBusy
        exportButtons.forEach { it.isEnabled = canExport }
    }

    private fun fetchPlot(url: String) {
        if (url.isBlank()) {
            setStatus("제타 캐릭터 공개 URL을 입력해 주세요.", isError = true)
            return
        }
        if (isBusy) return
        setBusy(true, "공개 제타 페이지 정보를 불러오는 중...")

        scope.launch {
            try {
                val (plot, cover, bitmap) = withContext(Dispatchers.IO) {
                    val parsed = ZetaParser.fetchAndParseZetaUrl(url)
                    val dl = parsed.coverImageUrl?.let { RisuExporter.downloadPublicImage(it, 12_000) }
                    val bmp = dl?.first?.let { bytes ->
                        BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                    }
                    Triple(parsed, dl, bmp)
                }
                currentPlot = plot
                preloadedCover = cover
                renderPlot(plot, bitmap)
                setBusy(false)
                setStatus(
                    "불러오기 완료: '${plot.name}' (로어북 ${plot.lorebooks.size}개) — 저작권 확인 체크 후 전송/저장하세요.",
                    isSuccess = true,
                )
            } catch (e: ZetaParseException) {
                setBusy(false)
                setStatus(e.message ?: "불러오기 실패", isError = true)
            } catch (e: Exception) {
                setBusy(false)
                setStatus("오류가 발생했습니다: ${e.message}", isError = true)
            }
        }
    }

    private fun renderPlot(plot: ZetaPlot, coverBitmap: Bitmap?) {
        tvPlotName.text = plot.name
        val creatorParts = ArrayList<String>()
        if (plot.creatorName.isNotEmpty()) creatorParts.add(plot.creatorName)
        if (plot.creatorUsername.isNotEmpty()) creatorParts.add("@${plot.creatorUsername}")
        val creatorLabel = creatorParts.joinToString(" ").ifEmpty { "알 수 없음" }
        tvPlotMeta.text = "원작자: $creatorLabel · 등장인물 ${plot.characters.size}명 · 인트로 ${plot.intros.size}개"
        tvPlotShortDesc.text = plot.shortDescription.ifEmpty { "(한 줄 소개 없음)" }

        val f = plot.publicFlags
        tvPublicFlags.text =
            "공개 상태: 소개글 [${if (f["isAboutPublic"] == true) "공개" else "없음/비공개"}] · " +
                "상세설명 [${if (f["isLongDescriptionPublic"] == true) "공개" else "비공개"}] · " +
                "예시대화 [${if (f["isExampleConversationPublic"] == true) "공개" else "비공개"}]"

        if (plot.hashtags.isNotEmpty()) {
            tvTags.visibility = View.VISIBLE
            tvTags.text = plot.hashtags.take(10).joinToString(" ") { "#$it" }
        } else {
            tvTags.visibility = View.GONE
        }

        if (coverBitmap != null) {
            ivCover.setImageBitmap(coverBitmap)
        } else {
            ivCover.setImageDrawable(null)
        }

        tvPreviewBody.text = RisuConverter.buildPreviewText(plot, cbReplaceGuest.isChecked)

        // Render lorebooks
        lorebookContainer.removeAllViews()
        lorebookCheckboxes.clear()
        tvLorebooksHeader.text = "연결된 공개 로어북 (${plot.lorebooks.size})"

        if (plot.lorebooks.isEmpty()) {
            val emptyTv = TextView(this).apply {
                text = "연결된 공개 로어북이 없습니다."
                setTextColor(ContextCompat.getColor(this@MainActivity, R.color.text_muted))
                textSize = 12.5f
                setPadding(8, 12, 8, 12)
            }
            lorebookContainer.addView(emptyTv)
        } else {
            val inflater = LayoutInflater.from(this)
            for (lb in plot.lorebooks) {
                val row = inflater.inflate(R.layout.item_lorebook, lorebookContainer, false)
                val cb = row.findViewById<CheckBox>(R.id.cbLorebook)
                val meta = row.findViewById<TextView>(R.id.tvLorebookMeta)
                val itemCount = lb.items.count { !it.blacklisted }
                val shareTag = if (lb.isSharingEnabled) "[공유 허용]" else "[플롯 전용]"
                cb.text = "${lb.title} (${itemCount}개 항목)"
                cb.isChecked = !lb.blacklisted
                val metaParts = ArrayList<String>()
                metaParts.add(shareTag)
                if (lb.creatorUsername.isNotEmpty()) metaParts.add("@${lb.creatorUsername}")
                if (lb.description.isNotEmpty()) metaParts.add(lb.description.replace("\n", " ").take(100))
                meta.text = metaParts.joinToString(" · ")
                lorebookCheckboxes[lb.id] = cb
                lorebookContainer.addView(row)
            }
        }

        resultSection.visibility = View.VISIBLE
        syncButtons()
    }

    private fun currentExportOptions(): ExportOptions {
        val selectedIds = lorebookCheckboxes.filterValues { it.isChecked }.keys.toSet()
        return ExportOptions(
            convert = ConvertOptions(
                includeLorebooks = selectedIds.isNotEmpty(),
                selectedLorebookIds = selectedIds,
                includeChatProfiles = cbChatProfiles.isChecked,
                replaceGuestPlaceholder = cbReplaceGuest.isChecked,
                groupLorebooksInFolders = cbFolderLbs.isChecked,
            ),
            includeImage = cbIncludeImage.isChecked,
            includeExtraImages = cbExtraImages.isChecked,
        )
    }

    private fun androidConvertImageToPng(rawBytes: ByteArray): ByteArray? {
        val bmp = BitmapFactory.decodeByteArray(rawBytes, 0, rawBytes.size) ?: return null
        val out = ByteArrayOutputStream()
        bmp.compress(Bitmap.CompressFormat.PNG, 100, out)
        bmp.recycle()
        return out.toByteArray()
    }

    private enum class ExportAction {
        OPEN_RISUNEST_CHARX,
        SEND_RISUNEST_PNG,
        SAVE_CHARX,
        SAVE_PNG,
        SAVE_JSON,
        SAVE_LOREBOOK,
    }

    private fun runExport(action: ExportAction) {
        val plot = currentPlot ?: return
        if (!cbLegalAck.isChecked || isBusy) return

        val opts = currentExportOptions()
        val stem = RisuExporter.sanitizeFilename(plot.name, plot.plotId.ifEmpty { "zeta_character" })
        setBusy(true, "RisuNest 호환 파일 생성 중...")

        scope.launch {
            try {
                val message = withContext(Dispatchers.IO) {
                    when (action) {
                        ExportAction.OPEN_RISUNEST_CHARX -> {
                            val bytes = RisuExporter.exportCharxBytes(plot, opts, preloadedCover)
                            withContext(Dispatchers.Main) {
                                val direct = RisuNestBridge.openCharxInRisuNest(this@MainActivity, "$stem.charx", bytes)
                                if (direct) "RisuNest 모바일로 '$stem.charx'를 열었습니다."
                                else "'$stem.charx' 앱 선택 창을 열었습니다."
                            }
                        }
                        ExportAction.SEND_RISUNEST_PNG -> {
                            val bytes = RisuExporter.exportPngBytes(
                                plot,
                                opts,
                                preloadedCover,
                                convertToPng = ::androidConvertImageToPng,
                            )
                            withContext(Dispatchers.Main) {
                                val direct = RisuNestBridge.sendPngToRisuNest(this@MainActivity, "$stem.png", bytes)
                                if (direct) "RisuNest 모바일로 '$stem.png' 카드를 전송했습니다."
                                else "'$stem.png' 공유 창을 열었습니다."
                            }
                        }
                        ExportAction.SAVE_CHARX -> {
                            val bytes = RisuExporter.exportCharxBytes(plot, opts, preloadedCover)
                            val saved = RisuNestBridge.saveToDownloads(
                                this@MainActivity,
                                "$stem.charx",
                                "application/octet-stream",
                                bytes,
                            )
                            "저장 완료: $saved"
                        }
                        ExportAction.SAVE_PNG -> {
                            val bytes = RisuExporter.exportPngBytes(
                                plot,
                                opts,
                                preloadedCover,
                                convertToPng = ::androidConvertImageToPng,
                            )
                            val saved = RisuNestBridge.saveToDownloads(
                                this@MainActivity,
                                "$stem.png",
                                "image/png",
                                bytes,
                            )
                            "저장 완료: $saved"
                        }
                        ExportAction.SAVE_JSON -> {
                            val bytes = RisuExporter.exportJsonBytes(plot, opts)
                            val saved = RisuNestBridge.saveToDownloads(
                                this@MainActivity,
                                "$stem.card.v3.json",
                                "application/json",
                                bytes,
                            )
                            "저장 완료: $saved"
                        }
                        ExportAction.SAVE_LOREBOOK -> {
                            val bytes = RisuExporter.exportLorebookBytes(plot, opts)
                            val saved = RisuNestBridge.saveToDownloads(
                                this@MainActivity,
                                "$stem.lorebook.json",
                                "application/json",
                                bytes,
                            )
                            "저장 완료: $saved"
                        }
                    }
                }
                setBusy(false)
                setStatus(message, isSuccess = true)
                Toast.makeText(this@MainActivity, message, Toast.LENGTH_LONG).show()
            } catch (e: Exception) {
                setBusy(false)
                val err = "내보내기 실패: ${e.message}"
                setStatus(err, isError = true)
                Toast.makeText(this@MainActivity, err, Toast.LENGTH_LONG).show()
            }
        }
    }
}
