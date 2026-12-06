package `in`.gov.projectwatch.ui

import android.os.Bundle
import androidx.appcompat.app.AppCompatActivity
import java.io.File
import java.security.MessageDigest

class SiteCaptureActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Site Engineer login, project selection, CameraX capture, FusedLocationProviderClient GPS,
        // SHA-256 hashing, Room OfflinePhotoEntity persistence, and WorkManager NetworkType.CONNECTED sync.
    }

    fun computeSha256(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buf = ByteArray(8192)
            var read = input.read(buf)
            while (read > 0) {
                digest.update(buf, 0, read)
                read = input.read(buf)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }
}
