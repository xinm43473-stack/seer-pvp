package com.seerpeak.mobile;

import android.content.res.AssetManager;

import java.io.IOException;
import java.io.InputStream;

/** APK assets 读取。 */
public final class AndroidAssets implements AssetSource {

    private final AssetManager assets;

    public AndroidAssets(AssetManager assets) {
        this.assets = assets;
    }

    @Override
    public InputStream open(String path) throws IOException {
        return assets.open(path);
    }
}
