/* Jarvis.app: runs the Python program in the folder it stands in, inside its own process.

   macOS gives permissions (screen, mouse and keyboard, microphone) to a signed program. Started as a separate
   python, they would go to every Python script on this Mac. This way they are Jarvis's alone. They are tied to this
   exact file, so building it anew means that the person has to allow everything again: don't, unless it has changed.
*/

#include <Python.h>
#include <CoreFoundation/CoreFoundation.h>
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <string.h>
#include <unistd.h>

static void tell(CFStringRef text) {
    CFUserNotificationDisplayAlert(0, kCFUserNotificationStopAlertLevel, NULL, NULL, NULL, CFSTR("Jarvis can't start"), text,
                                   CFSTR("OK"), NULL, NULL, NULL);
}

static int has(const char *root, const char *file) {
    char path[PATH_MAX];
    snprintf(path, sizeof path, "%s/%s", root, file);
    return access(path, R_OK) == 0;
}

int main(int argc, char **argv) {
    char given[PATH_MAX], root[PATH_MAX], python[PATH_MAX], script[PATH_MAX];
    uint32_t size = sizeof given;
    if (_NSGetExecutablePath(given, &size) || !realpath(given, root)) return 1;
    for (int up = 0; up < 4; up++) *strrchr(root, '/') = 0; /* Jarvis.app/Contents/MacOS/Jarvis */
    if (!has(root, "jarvis/app.py")) strlcpy(root, JARVIS_FOLDER, sizeof root); /* the app was moved elsewhere */
    if (!has(root, "jarvis/app.py") || chdir(root)) {
        tell(CFSTR("I can't find or open my folder. If it was moved, double-click \"Set up on Mac\" in it again. If macOS "
                   "asked about a folder and you said no, allow it in System Settings > Privacy & Security > Files & Folders."));
        return 1;
    }
    snprintf(python, sizeof python, "%s/.venv/bin/python", root);

    PyConfig config;
    PyConfig_InitPythonConfig(&config);
    config.parse_argv = 0;
    PyStatus status = PyConfig_SetBytesString(&config, &config.program_name, python); /* this is how it finds .venv */
    if (!PyStatus_Exception(status)) status = PyConfig_SetBytesArgv(&config, argc - 1, argv + 1); /* without its own name */
    if (!PyStatus_Exception(status)) {
        /* `open Jarvis.app --args --check live_desktop` runs one of the checks in tests/ with Jarvis's permissions. */
        if (argc > 2 && !strcmp(argv[1], "--check") && !strncmp(argv[2], "live_", 5) && !strchr(argv[2], '/')) {
            snprintf(script, sizeof script, "%s/tests/%s.py", root, argv[2]);
            status = PyConfig_SetBytesString(&config, &config.run_filename, script);
            if (!PyStatus_Exception(status)) status = PyWideStringList_Insert(&config.argv, 0, config.run_filename);
        } else {
            status = PyConfig_SetString(&config, &config.run_module, L"jarvis");
            if (!PyStatus_Exception(status)) /* what `python -m` has there, and it means: look in this folder */
                status = PyWideStringList_Insert(&config.argv, 0, L"-m");
        }
    }
    if (!PyStatus_Exception(status)) status = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (PyStatus_Exception(status)) {
        tell(CFSTR("Something in my folder is missing. Double-click \"Set up on Mac\" in it to repair it."));
        return 1;
    }
    return Py_RunMain();
}
