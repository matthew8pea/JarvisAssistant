plugins { id("com.android.application"); id("org.jetbrains.kotlin.android") }
android {
    namespace = "com.cousincrew.jarvis"
    compileSdk = 34
    defaultConfig { applicationId = "com.cousincrew.jarvis"; minSdk = 34; targetSdk = 34; versionCode = 1; versionName = "1.0" }
    sourceSets["main"].assets.srcDirs("../../ui")  // the same page the PC app uses
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17" }
}
