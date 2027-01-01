package com.seerpeak.mobile;

import java.io.IOException;
import java.io.InputStream;

/** 资源读取抽象：APK 里是 AssetManager，桌面自测时是文件系统。 */
public interface AssetSource {
    InputStream open(String path) throws IOException;
}
