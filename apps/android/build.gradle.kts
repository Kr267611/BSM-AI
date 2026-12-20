// The Android Gradle plugin goes on the root classpath (Kotlin's Android plugin must see it), but only where the app
// is built (an Android SDK is present, as on GitHub Actions), so `gradle :core:test` works on any machine with Java.
buildscript {
    val androidSdk = System.getenv("ANDROID_HOME") != null || System.getenv("ANDROID_SDK_ROOT") != null ||
        File(rootDir, "local.properties").exists()
    if (androidSdk) {
        repositories {
            google()
            mavenCentral()
        }
        dependencies {
            classpath("com.android.tools.build:gradle:8.10.1")
        }
    }
}

plugins {
    kotlin("jvm") version "2.1.21" apply false
    kotlin("android") version "2.1.21" apply false
    kotlin("plugin.serialization") version "2.1.21" apply false
}
