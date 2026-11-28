import java.util.Properties

plugins {
    
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.serialization")
}

// Optional pre-filled server address and release signing for tester builds; git-ignored, never synced.
// the keystore is in the repo for testers, but the pasword is not,
val local = Properties().apply {
    rootProject.file("local.properties").takeIf { it.exists() }?.inputStream()?.use { load(it) }
}
fun quoted(key: String) = "\"" + (local.getProperty(key) ?: "").replace("\\", "\\\\").replace("\"", "\\\"") + "\""

android {
    namespace = "ai.sam.app"
    compileSdk = 35
    defaultConfig {
        applicationId = "ai.sam.app"
        minSdk = 29
        targetSdk = 35
        versionCode = 2
        versionName = "0.2"
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a") }
        buildConfigField("String", "DEFAULT_URL", quoted("sam.defaultUrl"))
        buildConfigField("String", "DEFAULT_TOKEN", quoted("sam.defaultToken"))   // tester builds shared as a link
        manifestPlaceholders["mapsKey"] = local.getProperty("sam.mapsKey") ?: ""      // Maps SDK for Android
    }
    signingConfigs {
        create("release") {
            storeFile = rootProject.file(local.getProperty("sam.keystore") ?: "sam-release.jks")
            storePassword = local.getProperty("sam.keystorePassword")
            keyAlias = "sam"
            keyPassword = local.getProperty("sam.keystorePassword")
        }
    }
    buildTypes {
        // debug also runs on the x86_64 emulator (screen checks); phones and car stereos are ARM, so release isn't
        debug { ndk { abiFilters += "x86_64" } }
        release {
            signingConfig = signingConfigs.getByName("release")
        }
    }
    buildFeatures { buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.7.3")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.31.0")
    implementation("androidx.car.app:app:1.4.0")   // Android Auto: Sam on the car's own screen
    implementation("com.google.android.gms:play-services-maps:19.2.0")   // Google's map on Sam's own screen
    testImplementation("junit:junit:4.13.2")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
    testImplementation("com.microsoft.onnxruntime:onnxruntime:1.31.0") // desktop runtime for the golden test
}
