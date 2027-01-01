package com.seerpeak.mobile;

import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;

/** 桌面自测用：把构建出的 assets 目录当成 APK assets。 */
public final class FileAssets implements AssetSource {

    private final File dir;

    public FileAssets(File dir) {
        this.dir = dir;
    }

    @Override
    public InputStream open(String path) throws IOException {
        return new FileInputStream(new File(dir, path));
    }
}
