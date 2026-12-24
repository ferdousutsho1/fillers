//! Fillers.exe: runs the Python that ships beside it inside this process, so the taskbar and
//! Task Manager show Fillers rather than Python.
#![windows_subsystem = "windows"]

use std::ffi::{c_void, CString, OsStr};
use std::os::windows::ffi::OsStrExt;
use std::path::Path;

type PyMain = unsafe extern "C" fn(i32, *mut *mut u16) -> i32;

#[link(name = "kernel32")]
extern "system" {
    fn LoadLibraryExW(name: *const u16, file: *mut c_void, flags: u32) -> *mut c_void;
    fn GetProcAddress(module: *mut c_void, name: *const i8) -> *mut c_void;
}
#[link(name = "user32")]
extern "system" {
    fn MessageBoxW(owner: *mut c_void, text: *const u16, title: *const u16, kind: u32) -> i32;
}
#[link(name = "ucrt")]
extern "C" {
    // Python reads the C runtime's copy of the environment, which SetEnvironmentVariable doesn't touch.
    fn _wputenv_s(name: *const u16, value: *const u16) -> i32;
}

const LOAD_WITH_ALTERED_SEARCH_PATH: u32 = 0x8;

fn wide(s: impl AsRef<OsStr>) -> Vec<u16> {
    s.as_ref().encode_wide().chain([0]).collect()
}

fn set_env(name: &str, value: impl AsRef<OsStr>) {
    unsafe { _wputenv_s(wide(name).as_ptr(), wide(value).as_ptr()) };
}

fn run(root: &Path) -> Option<i32> {
    let python = root.join("python");
    set_env("FILLERS_ROOT", root);
    set_env("PYTHONHOME", &python);
    set_env("PYTHONPATH", root.join("app").join("backend"));
    set_env("PYTHONNOUSERSITE", "1");
    set_env("PYTHONDONTWRITEBYTECODE", "1");
    set_env("PYTHONUTF8", "1");
    let mut args: Vec<Vec<u16>> = ["Fillers.exe", "-m", "textcut.desktop"].iter().map(wide).collect();
    let mut argv: Vec<*mut u16> = args.iter_mut().map(|a| a.as_mut_ptr()).collect();
    argv.push(std::ptr::null_mut());
    unsafe {
        let dll = wide(python.join("python312.dll"));
        let module = LoadLibraryExW(dll.as_ptr(), std::ptr::null_mut(), LOAD_WITH_ALTERED_SEARCH_PATH);
        if module.is_null() {
            return None;
        }
        let main = GetProcAddress(module, CString::new("Py_Main").ok()?.as_ptr() as *const i8);
        if main.is_null() {
            return None;
        }
        let main: PyMain = std::mem::transmute(main);
        Some(main(args.len() as i32, argv.as_mut_ptr()))
    }
}

fn main() {
    let exe = std::env::current_exe().unwrap_or_default();
    let code = exe.parent().and_then(run);
    if code != Some(0) {
        let text = "Fillers could not start because some of its files are missing or damaged. \
                    Installing it again fixes this. Your projects are safe.";
        unsafe { MessageBoxW(std::ptr::null_mut(), wide(text).as_ptr(), wide("Fillers").as_ptr(), 0x10) };
        std::process::exit(1);
    }
}
