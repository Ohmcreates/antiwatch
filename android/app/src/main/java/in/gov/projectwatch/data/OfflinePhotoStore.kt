package `in`.gov.projectwatch.data

import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.RoomDatabase

@Entity(tableName = "offline_photos")
data class OfflinePhotoEntity(
    @PrimaryKey val id: String,
    val projectId: String,
    val milestoneId: String,
    val filePath: String,
    val sha256: String,
    val lat: Double?,
    val lon: Double?,
    val accuracyMeters: Float?,
    val deviceCapturedAtIso: String,
    val uploadStatus: String = "pending", // pending | uploading | uploaded | failed
    val retryCount: Int = 0
)

@Dao
interface OfflinePhotoDao {
    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insert(photo: OfflinePhotoEntity)

    @Query("SELECT * FROM offline_photos WHERE uploadStatus IN ('pending', 'failed') ORDER BY deviceCapturedAtIso ASC")
    suspend fun pendingUploads(): List<OfflinePhotoEntity>

    @Query("UPDATE offline_photos SET uploadStatus = :status, retryCount = retryCount + 1 WHERE id = :id")
    suspend fun updateStatus(id: String, status: String)
}

@Database(entities = [OfflinePhotoEntity::class], version = 1, exportSchema = false)
abstract class AppDatabase : RoomDatabase() {
    abstract fun photoDao(): OfflinePhotoDao
}
