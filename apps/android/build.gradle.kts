// The Android Gradle plugin is declared in app/build.gradle.kts, so `gradle :core:test` works without the Android SDK.
plugins {
    kotlin("jvm") version "2.1.21" apply false
    kotlin("plugin.serialization") version "2.1.21" apply false
}
