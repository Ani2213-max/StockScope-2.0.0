package com.stockscope.app

import android.app.Application
import com.stockscope.app.data.SettingsStore
import com.stockscope.app.work.AlertScheduler

class StockScopeApp : Application() {
    override fun onCreate() {
        super.onCreate()
        AlertScheduler.ensureChannel(this)
        AlertScheduler.apply(this, SettingsStore(this).backgroundAlerts)
    }
}
