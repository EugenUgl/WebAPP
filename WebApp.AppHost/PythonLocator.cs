using System.Diagnostics;

namespace WebApp.AppHost;

/// <summary>Поиск базового интерпретатора Python для создания venv.</summary>
internal static class PythonLocator
{
    /// <summary>
    /// Возвращает путь к рабочему python или null.
    /// </summary>
    /// <remarks>
    /// Проверка идёт не по размеру файла: в Windows псевдонимы Microsoft Store
    /// (заглушка в WindowsApps) могут быть нулевого размера, а после установки
    /// Python через Store отдают реальный интерпретатор. Поэтому кандидат
    /// реально запускается с <c>--version</c>.
    /// </remarks>
    public static string? FindBasePython()
    {
        // 1. Явное указание разработчика имеет приоритет.
        var explicitPath = Environment.GetEnvironmentVariable("PYTHON_EXE");
        if (!string.IsNullOrWhiteSpace(explicitPath) && File.Exists(explicitPath) && TryRun(explicitPath))
        {
            return explicitPath;
        }

        // 2. Кандидаты из PATH.
        //    Каталог WindowsApps исключаем: это псевдонимы Microsoft Store, а не
        //    настоящий интерпретатор. `--version` через них отрабатывает, но
        //    DCP не может создать процесс («could not assign process to cleanup
        //    job: Access is denied»), и шаг создания venv падает.
        var path = Environment.GetEnvironmentVariable("PATH") ?? string.Empty;
        foreach (var dir in path.Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
        {
            if (IsStoreAliasDir(dir))
            {
                continue;
            }

            foreach (var exe in new[] { "python.exe", "python3.exe" })
            {
                var candidate = Path.Combine(dir, exe);
                if (File.Exists(candidate) && TryRun(candidate))
                {
                    return candidate;
                }
            }
        }

        // 3. Стандартные места установки (если PATH не настроен).
        var localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        foreach (var candidate in StandardCandidates(localAppData))
        {
            if (File.Exists(candidate) && TryRun(candidate))
            {
                return candidate;
            }
        }

        return null;
    }

    private static bool IsStoreAliasDir(string dir)
    {
        // Псевдонимы Store живут в %LOCALAPPDATA%\Microsoft\WindowsApps.
        var normalized = dir.Replace('/', '\\').TrimEnd('\\');
        return normalized.EndsWith(@"\Microsoft\WindowsApps", StringComparison.OrdinalIgnoreCase);
    }

    private static IEnumerable<string> StandardCandidates(string localAppData)
    {
        // Новый установщик python.org (Python install manager) кладёт ядра сюда.
        var coreDir = Path.Combine(localAppData, "Python");
        if (Directory.Exists(coreDir))
        {
            foreach (var dir in Directory.EnumerateDirectories(coreDir, "pythoncore-*"))
            {
                yield return Path.Combine(dir, "python.exe");
            }
        }

        // Классические установки в профиль и в корень диска.
        foreach (var ver in new[] { "313", "312", "311", "310" })
        {
            yield return Path.Combine(localAppData, "Programs", "Python", $"Python{ver}", "python.exe");
        }

        foreach (var dir in new[] { @"C:\", "" })
        {
            if (string.IsNullOrEmpty(dir))
            {
                continue;
            }

            foreach (var ver in new[] { "313", "312", "311", "310" })
            {
                yield return Path.Combine(dir, $"Python{ver}", "python.exe");
            }
        }
    }

    /// <summary>Проверяет, что интерпретатор реально запускается.</summary>
    private static bool TryRun(string pythonPath)
    {
        try
        {
            using var process = Process.Start(new ProcessStartInfo(pythonPath, "--version")
            {
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
                CreateNoWindow = true,
            });

            if (process is null)
            {
                return false;
            }

            // Заглушка Store висит или падает мгновенно — ограничиваем ожидание.
            if (!process.WaitForExit(5000))
            {
                try
                {
                    process.Kill(entireProcessTree: true);
                }
                catch (InvalidOperationException)
                {
                    // Процесс уже завершился.
                }

                return false;
            }

            return process.ExitCode == 0;
        }
        catch (Exception ex) when (ex is IOException or System.ComponentModel.Win32Exception or UnauthorizedAccessException)
        {
            return false;
        }
    }
}
