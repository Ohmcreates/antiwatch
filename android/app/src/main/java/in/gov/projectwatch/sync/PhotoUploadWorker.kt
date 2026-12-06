package `in`.gov.projectwatch.sync

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.WorkerParameters
import `in`.gov.projectwatch.data.AppDatabase
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.asRequestBody
import java.io.File

class PhotoUploadWorker(
    appContext: Context,
    params: WorkerParameters,
    private val db: AppDatabase,
    private val baseUrl: String,
    private val authTokenProvider: () -> String?
) : CoroutineWorker(appContext, params) {

    private val client = OkHttpClient()

    override suspend fun doWork(): Result {
        val token = authTokenProvider() ?: return Result.failure()
        val pending = db.photoDao().pendingUploads()
        for (item in pending) {
            val file = File(item.filePath)
            if (!file.exists()) {
                db.photoDao().updateStatus(item.id, "failed")
                continue
            }
            val body = MultipartBody.Builder()
                .setType(MultipartBody.FORM)
                .addFormDataPart("capture_method", "live_camera")
                .addFormDataPart("milestone_id", item.milestoneId)
                .addFormDataPart("device_captured_at", item.deviceCapturedAtIso)
                .addFormDataPart("lat", item.lat?.toString() ?: "")
                .addFormDataPart("lon", item.lon?.toString() ?: "")
                .addFormDataPart("gps_accuracy_m", item.accuracyMeters?.toString() ?: "")
                .addFormDataPart("file", file.name, file.asRequestBody("image/jpeg".toMediaType()))
                .build()

            val req = Request.Builder()
                .url("$baseUrl/egov/projects/${item.projectId}/photos/capture")
                .addHeader("Authorization", "Bearer $token")
                .post(body)
                .build()

            client.newCall(req).execute().use { resp ->
                when {
                    resp.isSuccessful -> db.photoDao().updateStatus(item.id, "uploaded")
                    resp.code == 401 -> return Result.failure()
                    else -> {
                        db.photoDao().updateStatus(item.id, "failed")
                        return Result.retry()
                    }
                }
            }
        }
        return Result.success()
    }
}
