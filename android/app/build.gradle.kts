import java.net.URI
import java.security.MessageDigest

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

// Release signing. The permanent key lives outside the repo; CI decodes it from the
// ANDROID_KEYSTORE_B64 secret and a local build points ANDROID_KEYSTORE_FILE at the .jks.
// Each value comes from an environment variable, falling back to a Gradle property of the
// same name (-PANDROID_KEY_ALIAS=... or ~/.gradle/gradle.properties). Never commit any of them.
fun signingValue(name: String): String? =
    System.getenv(name)?.takeIf { it.isNotBlank() }
        ?: (project.findProperty(name) as String?)?.takeIf { it.isNotBlank() }

val releaseKeystoreFile = signingValue("ANDROID_KEYSTORE_FILE")?.let { file(it) }
val releaseKeystorePassword = signingValue("ANDROID_KEYSTORE_PASSWORD")
val releaseKeyAlias = signingValue("ANDROID_KEY_ALIAS")
val releaseKeyPassword = signingValue("ANDROID_KEY_PASSWORD")
val releaseSigningAvailable =
    releaseKeystoreFile?.isFile == true &&
        releaseKeystorePassword != null && releaseKeyAlias != null && releaseKeyPassword != null

// The phone runs the PC's own files, copied here when the app is built, so there is one source of truth.
val sharedFiles = listOf(
    "__init__", "ahead", "answers", "callaudio", "chunking", "cleanup", "corrections", "goods", "headings",
    "jargon", "layout", "numerals", "rambling", "spoken", "voice", "words",
).map { "$it.py" }
val copyShared by tasks.registering(Sync::class) {
    from(rootProject.file("../localflow")) { include(sharedFiles) }
    into(layout.buildDirectory.dir("shared/localflow"))
}

// The speech library: the official Android build of sherpa-onnx at commit 372085d35 (26 December 2026), because
// its latest release (2.0.4) cannot run Cohere Transcribe 2.0 Nano. Too big for Git, so it is fetched once.
val speechLibrary = file("libs/sherpa-onnx-372085d35.aar")
val speechLibrarySha = "5f52167e965994ce6f2ee5e1c5c252e116b6d77b8d5295c0b7033507c5d11211"
val fetchSpeechLibrary by tasks.registering {
    val target = speechLibrary
    val sha = speechLibrarySha
    outputs.file(target)
    onlyIf { !target.isFile }
    doLast {
        target.parentFile.mkdirs()
        val part = File(target.path + ".part")
        URI("https://github.com/DatafyingTech/LocalFlow/releases/download/phone-models-1/${target.name}")
            .toURL().openStream().use { i -> part.outputStream().use { i.copyTo(it) } }
        val found = MessageDigest.getInstance("SHA-256").digest(part.readBytes()).joinToString("") { "%02x".format(it) }
        check(found == sha) { "sherpa-onnx has the wrong checksum: $found" }
        check(part.renameTo(target))
    }
}

android {
    namespace = "tech.datafying.localflow"
    compileSdk = 35

    defaultConfig {
        applicationId = "tech.datafying.localflow"
        minSdk = 26
        targetSdk = 35
        versionCode = 9
        versionName = "0.3.0"
        ndk { abiFilters += "arm64-v8a" }      // the speech model needs a 64-bit phone
    }

    signingConfigs {
        create("release") {
            if (releaseSigningAvailable) {
                storeFile = releaseKeystoreFile
                storePassword = releaseKeystorePassword
                keyAlias = releaseKeyAlias
                keyPassword = releaseKeyPassword
            }
        }
    }

    buildTypes {
        debug {
            // Local development build, signed with the machine's auto-generated debug key.
            // It is NOT what the GitHub release ships (see the release build type). It has its own
            // id and name (src/debug/res), so it installs beside the released app.
            applicationIdSuffix = ".test"
            isMinifyEnabled = false
        }
        release {
            // What the GitHub release ships. Signed with the one permanent LocalFlow key so a
            // new version installs over the old one. Not shrunk yet: keep stack traces readable.
            isMinifyEnabled = false
            isDebuggable = false
            if (releaseSigningAvailable) {
                signingConfig = signingConfigs.getByName("release")
            } else {
                logger.warn(
                    "LocalFlow: release signing not configured (ANDROID_KEYSTORE_FILE / " +
                        "ANDROID_KEYSTORE_PASSWORD / ANDROID_KEY_ALIAS / ANDROID_KEY_PASSWORD " +
                        "missing) - assembleRelease will produce an UNSIGNED APK."
                )
            }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }

    buildFeatures {
        buildConfig = true
    }

    testOptions {
        unitTests {
            isIncludeAndroidResources = true
            all {
                it.maxHeapSize = "2g"
                // Pictures of the dot and the screens are only written when asked for:
                // LOCALFLOW_PICTURES=some/folder ./gradlew testDebugUnitTest
                it.inputs.property("pictures", System.getenv("LOCALFLOW_PICTURES") ?: "")
            }
        }
    }

    lint {
        // Lint runs in CI for the report; warnings must not turn the build red.
        abortOnError = false
        checkReleaseBuilds = false
    }
}

chaquopy {
    defaultConfig {
        version = "3.14"
        (project.findProperty("buildPython") as String?)?.let { buildPython(it) }
        pip { install("numpy==2.6.0") }
        pyc { src = true }
    }
    sourceSets { getByName("main") { srcDir(layout.buildDirectory.dir("shared")) } }
}
tasks.matching { it.name.contains("PythonSources") }.configureEach { dependsOn(copyShared) }
tasks.named("preBuild") { dependsOn(fetchSpeechLibrary) }

dependencies {
    implementation(files(speechLibrary))
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    testImplementation("junit:junit:4.13.2")
    // Tests only: draws the real views off screen, and answers the network client.
    testImplementation("org.robolectric:robolectric:4.14.1")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
}
