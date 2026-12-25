import java.util.Properties
import java.io.FileInputStream

plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

android {
    namespace = "com.minori.pjskborder"
    compileSdk {
        version = release(37) {
            minorApiLevel = 0
        }
    }

    defaultConfig {
        applicationId = "com.minori.pjskborder"
        minSdk = 24
        targetSdk = 37
        versionCode = 15
        versionName = "1.4.1"
        ndk {
            abiFilters += listOf("arm64-v8a", "x86_64")
        }
    }

    val keystorePropsFile = rootProject.file("keystore.properties")
    val keystoreProps = Properties()
    if (keystorePropsFile.exists()) {
        keystoreProps.load(FileInputStream(keystorePropsFile))
    }

    signingConfigs {
        create("release") {
            storeFile = rootProject.file(keystoreProps.getProperty("storeFile", "keystore/fesekai.jks"))
            storePassword = keystoreProps.getProperty("storePassword")
                ?: System.getenv("FE_STORE_PASSWORD") ?: ""
            keyAlias = keystoreProps.getProperty("keyAlias", "fesekai")
            keyPassword = keystoreProps.getProperty("keyPassword")
                ?: System.getenv("FE_KEY_PASSWORD") ?: ""
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

chaquopy {
    defaultConfig {
        version = "3.12"
        // 本机构建用的 Python：环境变量 FE_PYTHON，或 -PpythonPath=...，默认 PATH 里的 python
        val fePython = System.getenv("FE_PYTHON")
            ?: (project.findProperty("pythonPath") as String?)
            ?: "python"
        buildPython(fePython)
        pip {
            install("pillow")
            install("certifi")
        }
    }
}
