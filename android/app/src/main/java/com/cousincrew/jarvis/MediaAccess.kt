package com.cousincrew.jarvis

import android.service.notification.NotificationListenerService

/** Android only shares other apps' media controls with a notification listener. It reads nothing. */
class MediaAccess : NotificationListenerService()
