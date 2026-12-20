// Native per-user Windows bootstrap. No elevation, PowerShell policy changes or shell parsing.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <shobjidl.h>
#include <shlobj.h>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace fs = std::filesystem;
using std::wstring;

static fs::path known(REFKNOWNFOLDERID id) {
    PWSTR p = nullptr;
    if (FAILED(SHGetKnownFolderPath(id, KF_FLAG_DEFAULT, nullptr, &p)))
        throw std::runtime_error("Missing Windows user folder.");
    fs::path path(p);
    CoTaskMemFree(p);
    return path;
}

static wstring quote(const fs::path& path) {
    return L"\"" + path.native() + L"\"";
}

static bool run(const fs::path& exe, const wstring& args) {
    if (exe.empty()) return false;
    STARTUPINFOW startup{sizeof(STARTUPINFOW)};
    PROCESS_INFORMATION process{};
    wstring cmd = quote(exe) + L" " + args;
    if (!CreateProcessW(exe.c_str(), cmd.data(), nullptr, nullptr, FALSE, 0,
                        nullptr, nullptr, &startup, &process)) return false;
    CloseHandle(process.hThread);
    DWORD status = 1;
    if (WaitForSingleObject(process.hProcess, INFINITE) == WAIT_OBJECT_0)
        GetExitCodeProcess(process.hProcess, &status);
    CloseHandle(process.hProcess);
    return status == 0;
}

static fs::path python(const fs::path& local) {
    std::vector<fs::path> candidates{local / L"Programs/Python/Python312/python.exe"};
    for (HKEY hive : {HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE}) {
        wchar_t value[4096]{};
        DWORD bytes = sizeof(value);
        if (RegGetValueW(hive, LR"(Software\Python\PythonCore\3.12\InstallPath)",
                         L"ExecutablePath", RRF_RT_REG_SZ, nullptr, value, &bytes) == ERROR_SUCCESS)
            candidates.emplace_back(value);
    }
    for (auto& path : candidates) {
        if (path.is_absolute() && run(path, LR"py(-I -c "import sys, tkinter; sys.exit(sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32)")py"))
            return path;
    }
    return {};
}

static void shortcut(const fs::path& path, const fs::path& root, const wchar_t* option) {
    auto exe = root / L".venv-gcm/Scripts/pythonw.exe";
    wstring args = L"-I " + quote(root / L"tools/launch_windows.py");
    args += option;
    IShellLinkW* link = nullptr;
    if (FAILED(CoCreateInstance(CLSID_ShellLink, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&link))))
        throw std::runtime_error("Cannot create shortcut.");
    IPersistFile* file = nullptr;
    bool ok = SUCCEEDED(link->SetPath(exe.c_str())) && SUCCEEDED(link->SetArguments(args.c_str()))
        && SUCCEEDED(link->SetWorkingDirectory(root.c_str()))
        && SUCCEEDED(link->QueryInterface(IID_PPV_ARGS(&file)))
        && SUCCEEDED(file->Save(path.c_str(), TRUE));
    if (file) file->Release();
    link->Release();
    if (!ok) throw std::runtime_error("Cannot save shortcut.");
}

static int install(int argc, wchar_t** argv) {
    const bool smoke = argc == 4 && wstring(argv[1]) == L"--smoke";
    if (argc != 1 && !smoke) return 2;
    wchar_t module[32768]{};
    if (!GetModuleFileNameW(nullptr, module, 32768)) return 2;
    fs::path kit = fs::path(module).parent_path();
    auto local = known(FOLDERID_LocalAppData);
    auto base = smoke ? fs::path(argv[3]) : local / L"Programs/GameClipMaster";
    auto root = base / GCM_BUILD_ID;
    auto py = smoke ? fs::path(argv[2]) : python(local);
    std::wcout << L"Game Clip Master  |  Installing for this Windows user in " << root << std::endl;
    if (!smoke && py.empty()) {
        std::cout << "Installing Python 3.12 x64 for this user with WinGet..." << std::endl;
        auto winget = local / L"Microsoft/WindowsApps/winget.exe";
        run(winget, L"install --id Python.Python.3.12 --exact --source winget --scope user --architecture x64 --silent --accept-source-agreements --accept-package-agreements");
        py = python(local);
    }
    if (py.empty()) throw std::runtime_error("Install Python 3.12 x64 with Tcl/Tk and try again.");
    if (!run(py, L"-I " + quote(kit / L"tools/setup_windows.py") + L" " + quote(root)))
        throw std::runtime_error("Installation failed. See the message above.");
    auto menu = smoke ? base : known(FOLDERID_Programs);
    shortcut(menu / L"Game Clip Master.lnk", root, L"");
    shortcut(menu / L"Game Clip Master - Restore original.lnk", root, L" --restore");
    shortcut(menu / L"Game Clip Master - Safe mode.lnk", root, L" --safe");
    if (smoke) {
        if (!fs::is_regular_file(menu / L"Game Clip Master.lnk")) return 3;
        std::cout << "Managed installer and Start menu shortcuts verified." << std::endl;
    } else {
        auto path = menu / L"Game Clip Master.lnk";
        if (reinterpret_cast<INT_PTR>(ShellExecuteW(nullptr, L"open", path.c_str(), nullptr,
                                                   root.c_str(), SW_SHOWNORMAL)) <= 32)
            throw std::runtime_error("Setup completed. Open Game Clip Master from Start.");
    }
    return 0;
}

int wmain(int argc, wchar_t** argv) {
    if (FAILED(CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED))) return 1;
    int code = 1;
    try {
        code = install(argc, argv);
    } catch (const std::exception& e) {
        std::cerr << e.what() << std::endl;
        if (argc == 1) {
            std::cerr << "Press Enter to close." << std::endl;
            std::cin.get();
        }
    }
    CoUninitialize();
    return code;
}
