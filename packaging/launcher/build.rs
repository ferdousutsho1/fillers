fn main() {
    println!("cargo:rerun-if-env-changed=FILLERS_VERSION");
    println!("cargo:rerun-if-changed=../../backend/textcut/assets/fillers.ico");
    let version = std::env::var("FILLERS_VERSION").unwrap_or_else(|_| "0.0.0".into());
    let mut parts = version.split('.').map(|p| p.parse::<u64>().unwrap_or(0));
    let mut n = || parts.next().unwrap_or(0);
    let packed = (n() << 48) | (n() << 32) | (n() << 16);
    winresource::WindowsResource::new()
        .set_icon("../../backend/textcut/assets/fillers.ico")
        .set("ProductName", "Fillers")
        .set("FileDescription", "Fillers")
        .set("FileVersion", &version)
        .set("ProductVersion", &version)
        .set_version_info(winresource::VersionInfo::FILEVERSION, packed)
        .set_version_info(winresource::VersionInfo::PRODUCTVERSION, packed)
        // Windows limits paths to 260 characters unless a program says it can handle longer ones.
        .set_manifest(
            r#"<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security><requestedPrivileges>
    <requestedExecutionLevel level="asInvoker" uiAccess="false"/>
  </requestedPrivileges></security></trustInfo>
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1"><application>
    <supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/>
  </application></compatibility>
  <application xmlns="urn:schemas-microsoft-com:asm.v3"><windowsSettings>
    <longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware>
  </windowsSettings></application>
</assembly>"#,
        )
        .compile()
        .unwrap();
}
