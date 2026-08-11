[app]

# (str) Title of your application
title = 命运轮盘

# (str) Package name
package.name = fate_wheel

# (str) Package domain (needed for android/ios packaging)
package.domain = com.tangjiasanshao

# (str) Source code where the main.py lives
source.dir = .

# (list) Source files to include (let empty to include all the files)
source.include_exts = py,png,jpg,ttf,ttc,otf,json

# (list) List of inclusions using pattern matching
source.include_patterns = fonts/*

# (list) Source files to exclude
source.exclude_exts = spec,pyc,pyo

# (list) List of directory to exclude
source.exclude_dirs = tests, .git, bin

# (list) List of exclusions using pattern matching
source.exclude_patterns = *__pycache__*,*.pyc

# (str) Application versioning (method 1)
version = 1.0

# (str) Application versioning (method 2)
# version.regex = __version__ = ['"](.*)['"]
# version.filename = %(source.dir)s/main.py

# (list) Application requirements
# kivy 2.2+ 已内建中文渲染（基于 SDL2 + freetype），无需额外字体即可显示中文
requirements = hostpython3==3.11,python3==3.11,cython==0.29.36,kivy==2.2.1,pillow

# (str) Custom source folders for requirements
# requirements.source.kivy = ../../kivy

# (list) Garden requirements
# garden_requirements =

# (str) Presplash of the application
# presplash.filename = %(source.dir)s/data/presplash.png

# (str) Icon of the application
# icon.filename = %(source.dir)s/data/icon.png

# (str) Supported orientation (one of landscape, sensor, portrait or all)
orientation = portrait

# (list) List of service to declare
# services = NAME:ENTRYPOINT_TO_PY,NAME2:ENTRYPOINT2_TO_PY

#
# OSX Specific
#

#
# Android specific
#

# (bool) Indicate if the application should be fullscreen or not
fullscreen = 0

# (string) Presplash background color (for new android toolchain)
# Supported formats are: #RRGGBB #RRGGBBAA or one of the following names:
# red, blue, green, black, white, gray, cyan, magenta, yellow, lightgray,
# darkgray, grey, lightgrey, darkgrey, aqua, fuchsia, lime, maroon, navy,
# olive, purple, silver, teal.
# android.presplash_color = #FFFFFF

# (string) Aditional permissions
# android.permissions = INTERNET, READ_EXTERNAL_STORAGE, WRITE_EXTERNAL_STORAGE

# (int) Target Android API, should be as high as possible.
# android.api = 34

# (int) Minimum API your APK will support.
android.minapi = 21

# (int) Android SDK version to use
# android.sdk = 34

# (str) Android NDK version to use
# android.ndk = 25b

# (int) Android NDK API to use. This is the minimum API your NDK was built for
android.ndk_api = 21

# (bool) Android advanced features (scrcpy, etc.)
android.advanced_features = False

# (bool) Use --private data storage (True) or --dir public (False)
android.private_storage = True

# (str) Android logcat filters to use
# android.logcat_filters = *:S python:D

# (bool) Copy library instead of making a libsoftlink
# android.copy_libs = 1

# (str) The Android arch to build for
android.archs = arm64-v8a, armeabi-v7a

# (bool) Open the app with a foreground service (for android 8.0+)
android.foreground_service = False

# (bool) If True, then skip trying to update the Android sdk
# This can be useful to avoid excess Internet requests when using the
# Kivy Android Docker images
# android.skip_update = False

# (bool) If True, then automatically accept SDK license
android.accept_sdk_license = True

# (str) property that defines the cache directory.
# android.cache_dir = /home/user/.buildozer/cache

# (list) List of Android dependencies
# android.gradle_dependencies = com.google.android.gms:play-services-ads:+

# (str) python-for-android branch to use
# p4a.branch = develop

# (str) OUYA Console name
# For Android-based OUYA console
# ouya.name = ouyaconsole

# (str) Mobile Ads Application Id
# fills out %AppId% value inside your environment variables
# android.admob_app_id = 0appid0

# (bool) Show build logs
# android.show_build_log = False

# (list) Android additional libraries to copy into libs/armeabi
# android.add_libs_armeabi = libs/android/*.so

# (bool) Enable AndroidX
android.enable_androidx = True

# (str) Extra files to include in the apk
# android.add_src = src

# (list) Python files to NOT pull from the apk (for _your_ app only)
# android.remove_python_files = src/custom_script.py

# (str) The directory in which python-for-android should look for your own build recipes.
# p4a.local_recipes = myrecipes

# (list) List of blacklist pattern for the source
# android.blacklist_source = lib/include

# (str) Android entry point, default is ok for Kivy-based app
android.entrypoint = org.kivy.android.PythonActivity

# (list) Pattern to whitelist for the whole project
# android.whitelist =

# (str) Path to a custom whitelist
# android.whitelist_src =

# (str) Path to a custom blacklist
# android.blacklist_src =

# (bool) If True, the manifest will be updated with intent filters
# that launch the app when a file of the given extension is opened.
# android.manifest.intent_filters =

# (str) Extra xml to write directly inside the <manifest> element
# android.extra_manifest_xml =

# (str) Extra xml to write directly inside the <application> element
# android.extra_manifest_application = """

# (str) python-for-android --release configuration
# android.release_unsigned = False

# (bool) Request runtime permissions (Android 6.0+)
# android.permissions = INTERNET, READ_EXTERNAL_STORAGE, WRITE_EXTERNAL_STORAGE
