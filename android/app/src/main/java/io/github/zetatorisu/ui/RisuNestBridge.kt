package io.github.zetatorisu.ui

import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import androidx.core.content.FileProvider
import io.github.zetatorisu.BuildConfig
import java.io.File
import java.io.IOException

/**
 * Native Android bridge for handing off `.charx` / `.png` directly into
 * RisuNest Mobile (`io.github.rsyumi.risunest`) and saving files to Downloads.
 *
 * Verified against RisuNest `AndroidManifest.xml` & `MainActivity.kt`:
 * - `.charx`: `ACTION_VIEW` with `content://` URI ending in `.charx`
 * - `.png`: `ACTION_SEND` (or `ACTION_VIEW`) with `image/png` + `EXTRA_STREAM`
 */
object RisuNestBridge {

    const val RISUNEST_PACKAGE = "io.github.rsyumi.risunest"

    fun isRisuNestInstalled(context: Context): Boolean =
        try {
            @Suppress("DEPRECATION")
            context.packageManager.getPackageInfo(RISUNEST_PACKAGE, 0)
            true
        } catch (_: Exception) {
            false
        }

    fun stageForShare(context: Context, filename: String, bytes: ByteArray): Uri {
        val dir = File(context.cacheDir, "exports").apply { mkdirs() }
        // Clean stale staged files older than 1 hour
        val cutoff = System.currentTimeMillis() - 3_600_000L
        dir.listFiles()?.forEach { f ->
            if (f.isFile && f.lastModified() < cutoff) f.delete()
        }
        val target = File(dir, filename)
        target.writeBytes(bytes)
        return FileProvider.getUriForFile(
            context,
            "${BuildConfig.APPLICATION_ID}.fileprovider",
            target,
        )
    }

    /**
     * Launch `.charx` via `ACTION_VIEW` directly into RisuNest Mobile (or chooser if not installed).
     * Returns `true` if sent directly to RisuNest Mobile, `false` if opened via system chooser.
     */
    fun openCharxInRisuNest(context: Context, filename: String, bytes: ByteArray): Boolean {
        val uri = stageForShare(context, filename, bytes)
        val installed = isRisuNestInstalled(context)

        if (installed) {
            val direct = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, "application/octet-stream")
                setPackage(RISUNEST_PACKAGE)
                clipData = ClipData.newRawUri(filename, uri)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            context.grantUriPermission(RISUNEST_PACKAGE, uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            try {
                context.startActivity(direct)
                return true
            } catch (_: ActivityNotFoundException) {
                // Fall through to chooser
            }
        }

        val fallback = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/octet-stream")
            clipData = ClipData.newRawUri(filename, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(Intent.createChooser(fallback, "RisuNest 또는 앱으로 열기"))
        return false
    }

    /**
     * Send `.png` card via `ACTION_SEND` (`image/png`) directly to RisuNest Mobile (or chooser).
     */
    fun sendPngToRisuNest(context: Context, filename: String, bytes: ByteArray): Boolean {
        val uri = stageForShare(context, filename, bytes)
        val installed = isRisuNestInstalled(context)

        if (installed) {
            val direct = Intent(Intent.ACTION_SEND).apply {
                type = "image/png"
                putExtra(Intent.EXTRA_STREAM, uri)
                setPackage(RISUNEST_PACKAGE)
                clipData = ClipData.newRawUri(filename, uri)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            context.grantUriPermission(RISUNEST_PACKAGE, uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            try {
                context.startActivity(direct)
                return true
            } catch (_: ActivityNotFoundException) {
                // Fall through to chooser
            }
        }

        val share = Intent(Intent.ACTION_SEND).apply {
            type = "image/png"
            putExtra(Intent.EXTRA_STREAM, uri)
            clipData = ClipData.newRawUri(filename, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(Intent.createChooser(share, "RisuNest 또는 앱으로 보내기"))
        return false
    }

    /**
     * Save exported bytes to public `Download/zeta-to-risu/` using MediaStore (API 29+)
     * with zero storage permission required on Android 10+.
     * Returns a human-readable saved path description.
     */
    fun saveToDownloads(
        context: Context,
        filename: String,
        mimeType: String,
        bytes: ByteArray,
    ): String {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val values = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, filename)
                put(MediaStore.Downloads.MIME_TYPE, mimeType)
                put(MediaStore.Downloads.RELATIVE_PATH, "${Environment.DIRECTORY_DOWNLOADS}/zeta-to-risu")
                put(MediaStore.Downloads.IS_PENDING, 1)
            }
            val resolver = context.contentResolver
            val itemUri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                ?: throw IOException("다운로드 폴더에 파일을 생성하지 못했습니다.")
            try {
                resolver.openOutputStream(itemUri)?.use { out ->
                    out.write(bytes)
                } ?: throw IOException("출력 스트림을 열지 못했습니다.")
                values.clear()
                values.put(MediaStore.Downloads.IS_PENDING, 0)
                resolver.update(itemUri, values, null, null)
            } catch (e: Exception) {
                resolver.delete(itemUri, null, null)
                throw e
            }
            return "Download/zeta-to-risu/$filename"
        }

        // Android 7.0 - 9.0 fallback
        @Suppress("DEPRECATION")
        val legacyDir = File(
            Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS),
            "zeta-to-risu",
        )
        val outDir = if (legacyDir.exists() || legacyDir.mkdirs()) {
            legacyDir
        } else {
            File(context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS), "zeta-to-risu").apply { mkdirs() }
        }
        val dest = File(outDir, filename)
        dest.writeBytes(bytes)
        return dest.absolutePath
    }
}
