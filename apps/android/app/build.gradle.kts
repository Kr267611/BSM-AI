import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    kotlin("android")
}

// The version comes from the release tag (android-v0.1.2 -> -PappVersion=0.1.2); 0.1.2 -> versionCode 102.
val appVersion = (findProperty("appVersion") as String?) ?: "0.1.0"
val versionParts = appVersion.split(".").map { it.toInt() }
require(versionParts.size == 3) { "appVersion must look like 0.1.0" }

// Release builds are signed with the key from scripts/make_signing_key.py (the release workflow decodes it from the
// ANDROID_KEYSTORE_B64 secret). Without it, assembleRelease gives an unsigned APK that no phone installs.
val keystoreFile: String? = System.getenv("ANDROID_KEYSTORE_FILE")
val keystorePassword: String? = System.getenv("ANDROID_KEYSTORE_PASSWORD")?.trim()  // a paste may add a space or \r

android {
    namespace = "com.bsmai.phone"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.bsmai.phone"
        minSdk = 26
        targetSdk = 35
        versionName = appVersion
        versionCode = versionParts[0] * 10000 + versionParts[1] * 100 + versionParts[2]
        // The same servers as the desktop app (apps/desktop/pairing.py) and the PC connector.
        buildConfigField("String", "WEB_URL", "\"https://bsm-ai-rho.vercel.app\"")
        buildConfigField("String", "API_URL", "\"https://bsm-ai.onrender.com\"")
        buildConfigField("String", "WS_URL", "\"wss://bsm-ai.onrender.com/api/pc/connect\"")
    }

    buildFeatures {
        buildConfig = true
    }

    signingConfigs {
        if (keystoreFile != null) {
            create("release") {
                storeFile = file(keystoreFile)
                storeType = "PKCS12"
                storePassword = keystorePassword
                keyAlias = "bsm-ai"
                keyPassword = keystorePassword
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            if (keystoreFile != null) signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin {
    compilerOptions { jvmTarget.set(JvmTarget.JVM_17) }
}

dependencies {
    implementation(project(":core"))
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.8.1")
    implementation("androidx.core:core-ktx:1.16.0")
    implementation("androidx.activity:activity-ktx:1.10.1")
    implementation("androidx.webkit:webkit:1.13.0")
    implementation("androidx.browser:browser:1.8.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
}
