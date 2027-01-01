// Instalador de Cacharro: un solo .exe con todo el programa dentro. Lo compila crear.ps1.
// Copia el programa a %LOCALAPPDATA%\Programs\Cacharro y lanza instalar_cacharro.ps1 -Auto.
// Con /actualizar lo hace sin preguntar nada y vuelve a abrir Cacharro (lo usa su botón «Actualizar»).
// Con /desinstalar lo quita (lo usa «Aplicaciones instaladas» de Windows).
// Para pruebas: con CACHARRO_PRUEBA=<carpeta> instala ahí solo, sin tocar el resto del PC, y guarda fotos de la ventana.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Management;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Instalador de Cacharro")]
[assembly: AssemblyDescription("Instala Cacharro, asistente por voz de código abierto")]
[assembly: AssemblyCompany("Tonyonoexiste (github.com/Tonyonoexiste/cacharro)")]
[assembly: AssemblyCopyright("Código abierto, licencia Apache-2.0")]
[assembly: AssemblyProduct("Cacharro")]
[assembly: AssemblyVersion("1.1.0.0")]

static class Programa
{
    public static readonly string Prueba = Environment.GetEnvironmentVariable("CACHARRO_PRUEBA");
    public static bool EsPrueba { get { return !string.IsNullOrEmpty(Prueba); } }
    public static string Destino { get { return EsPrueba ? Path.Combine(Prueba, "programa") : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Cacharro"); } }
    public static string Datos { get { return EsPrueba ? Path.Combine(Prueba, "datos") : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".openjarvis"); } }
    public const string Registro = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\Cacharro";

    [STAThread]
    static void Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        bool primero;
        using (new Mutex(true, "CacharroInstalador" + (EsPrueba ? "Prueba" : ""), out primero))
        {
            if (!primero) { MessageBox.Show("El instalador de Cacharro ya está abierto.", "Cacharro"); return; }
            if (args.Length > 0 && args[0] == "/desinstalar") { Desinstalar(); return; }
            Application.Run(new Ventana(args.Length > 0 && args[0] == "/actualizar"));
        }
    }

    public static ProcessStartInfo PowerShell(string argumentos)
    {
        var p = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe"), "-NoProfile -ExecutionPolicy Bypass " + argumentos);
        p.UseShellExecute = false; p.CreateNoWindow = true;
        p.EnvironmentVariables.Remove("PSModulePath"); // abierto desde PowerShell 7, el 5 no encontraría sus módulos
        return p;
    }

    /// Cierra Cacharro si está abierto, para poder cambiar sus archivos.
    public static void Parar()
    {
        if (EsPrueba) return;
        using (var q = new ManagementObjectSearcher("SELECT ProcessId, CommandLine FROM Win32_Process WHERE Name LIKE 'python%'"))
        using (var procesos = q.Get())
            foreach (ManagementBaseObject o in procesos)
            {
                string orden = o["CommandLine"] as string ?? "";
                if (!orden.Contains("ultron.ultron_desktop") && !(orden.Contains("ultron.cli") && orden.Contains("serve"))) continue;
                try { using (var p = Process.GetProcessById(Convert.ToInt32(o["ProcessId"]))) { p.Kill(); p.WaitForExit(5000); } }
                catch (Exception) { } // ya se había cerrado
            }
        Thread.Sleep(800);
    }

    public static void Borrar(string carpeta)
    {
        for (int i = 0; Directory.Exists(carpeta); i++)
        {
            try { Directory.Delete(carpeta, true); }
            catch (Exception) { if (i == 5) throw; Thread.Sleep(700); } // algo la está usando todavía
        }
    }

    static void Desinstalar()
    {
        if (!EsPrueba && MessageBox.Show("¿Quitar Cacharro de este ordenador?", "Cacharro", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
        bool todo = !EsPrueba && MessageBox.Show("¿Borrar también tus ajustes? Son tu clave, tus cuentas conectadas, tus personajes y tus listas.\n\nNo se puede deshacer. Si piensas volver a instalarlo, pulsa «No».",
            "Cacharro", MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) == DialogResult.Yes;
        try
        {
            Parar();
            if (!EsPrueba)
            {
                using (var k = Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run", true)) if (k != null) k.DeleteValue("Ultron", false);
                foreach (var s in new[] { Environment.SpecialFolder.DesktopDirectory, Environment.SpecialFolder.Programs }) File.Delete(Path.Combine(Environment.GetFolderPath(s), "Cacharro.lnk"));
                Registry.CurrentUser.DeleteSubKeyTree(Registro, false);
            }
            if (todo) Borrar(Datos);
            else { Borrar(Path.Combine(Datos, "venv")); Borrar(Path.Combine(Datos, "python")); }
            if (!EsPrueba) MessageBox.Show("Cacharro se ha quitado." + (todo ? "" : " Tus ajustes siguen guardados por si vuelves."), "Cacharro");
            // este mismo .exe está dentro y no se puede borrar abierto, pero sí mover: Windows vacía los temporales
            var yo = Application.ExecutablePath;
            if (yo.StartsWith(Destino + "\\", StringComparison.OrdinalIgnoreCase))
                try { File.Move(yo, Path.Combine(Path.GetTempPath(), "Cacharro-desinstalado-" + Guid.NewGuid().ToString("N").Substring(0, 8) + ".exe")); } catch (Exception) { }
            Directory.SetCurrentDirectory(Path.GetTempPath());
            try { Borrar(Destino); } catch (Exception) { } // como mucho queda este .exe
        }
        catch (Exception e) { MessageBox.Show("No he podido quitarlo del todo: " + e.Message + "\n\nReinicia el ordenador y vuelve a intentarlo.", "Cacharro"); }
    }
}

class Ventana : Form
{
    static readonly Color Fondo = Color.FromArgb(10, 15, 20), Panel_ = Color.FromArgb(20, 28, 36), Texto = Color.FromArgb(230, 238, 244), Tenue = Color.FromArgb(150, 166, 178), Cian = Color.FromArgb(0, 229, 255);
    readonly Label titulo = new Label(), frase = new Label(), clavel = new Label(), paso = new Label(), detalle = new Label();
    readonly LinkLabel gratis = new LinkLabel(), registro = new LinkLabel();
    readonly TextBox clave = new TextBox();
    readonly CheckBox arranque = new CheckBox(), movil = new CheckBox(), despierto = new CheckBox();
    readonly Button boton = new Button();
    readonly Panel barra = new Panel(), relleno = new Panel();
    readonly System.Windows.Forms.Timer reloj = new System.Windows.Forms.Timer();
    readonly string log = Path.Combine(Path.GetTempPath(), "Cacharro-instalacion.log");
    readonly object cierre = new object();
    double meta, va; bool instalando, hecho; Process hijo; string ultimoPaso = "", fallo = "";

    readonly bool sola; // actualizar: con los ajustes que ya había, sin preguntar

    public Ventana(bool actualizar)
    {
        sola = actualizar;
        AutoScaleDimensions = new SizeF(96, 96); AutoScaleMode = AutoScaleMode.Dpi;
        Text = "Instalar Cacharro"; ClientSize = new Size(520, 470); BackColor = Fondo; ForeColor = Texto; Font = new Font("Segoe UI", 10);
        FormBorderStyle = FormBorderStyle.FixedSingle; MaximizeBox = false; StartPosition = FormStartPosition.CenterScreen;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        var foto = new PictureBox { Image = Image.FromStream(Recurso("icono")), SizeMode = PictureBoxSizeMode.Zoom, Bounds = new Rectangle(30, 24, 84, 84) };
        Pon(titulo, "Cacharro", 130, 28, 360, 42); titulo.Font = new Font("Segoe UI Semibold", 22); titulo.ForeColor = Cian;
        Pon(frase, "Tu asistente por voz para Windows", 133, 72, 360, 26); frase.ForeColor = Tenue;
        Pon(clavel, "Tu clave de Gemini", 30, 134, 200, 24);
        Pon(gratis, "Conseguir la mía gratis", 290, 134, 200, 24); gratis.TextAlign = ContentAlignment.TopRight;
        gratis.LinkClicked += delegate { Abre("https://aistudio.google.com/apikey"); };
        clave.SetBounds(30, 160, 460, 30); clave.UseSystemPasswordChar = true; clave.BackColor = Panel_; clave.ForeColor = Texto; clave.BorderStyle = BorderStyle.FixedSingle; clave.Font = new Font("Segoe UI", 12); clave.AccessibleName = "Tu clave de Gemini";
        Pon(detalle, "Cópiala y pégala aquí. También puedes dejarlo vacío y ponerla luego en Ajustes.", 30, 196, 460, 40); detalle.ForeColor = Tenue; detalle.Font = new Font("Segoe UI", 9);
        Casilla(arranque, "Que se abra solo al encender el ordenador", 244, true);
        Casilla(movil, "Usarlo también desde el móvil (Windows pedirá permiso)", 276, true);
        Casilla(despierto, "Que el ordenador no se duerma mientras esté enchufado", 308, false);
        Pon(paso, "", 30, 150, 460, 28); paso.Font = new Font("Segoe UI Semibold", 12); paso.Visible = false;
        barra.SetBounds(30, 186, 460, 10); barra.BackColor = Panel_; barra.Visible = false; relleno.BackColor = Cian; relleno.SetBounds(0, 0, 0, 10); barra.Controls.Add(relleno);
        Pon(registro, "Ver qué ha pasado", 30, 340, 460, 24); registro.Visible = false; registro.LinkClicked += delegate { Abre(log); };
        foreach (var l in new[] { gratis, registro }) { l.LinkColor = Cian; l.ActiveLinkColor = Texto; }
        boton.SetBounds(30, 372, 460, 52); boton.Text = "Instalar"; boton.FlatStyle = FlatStyle.Flat; boton.FlatAppearance.BorderSize = 0; boton.BackColor = Cian; boton.ForeColor = Color.Black; boton.Font = new Font("Segoe UI Semibold", 13); boton.Cursor = Cursors.Hand;
        boton.Click += delegate { if (instalando) return; if (hecho) { AbrirCacharro(); Close(); } else Empezar(); };
        var pie = new Label(); Pon(pie, "Ocupa unos 2 GB (3 GB con tarjeta NVIDIA) y necesita internet.", 30, 434, 460, 22); pie.ForeColor = Tenue; pie.Font = new Font("Segoe UI", 9); pie.TextAlign = ContentAlignment.TopCenter;
        Controls.AddRange(new Control[] { foto, clave, barra, boton }); AcceptButton = boton;
        reloj.Interval = 40; reloj.Tick += delegate { Avanza(); }; reloj.Start();
        FormClosing += Cerrando;
        if (File.Exists(Path.Combine(Programa.Destino, "pyproject.toml"))) { boton.Text = "Actualizar"; detalle.Text = "Ya tienes Cacharro: se actualizará sin perder tus ajustes. Deja la clave vacía para seguir con la que tienes."; }
        if (sola)
        {
            Text = "Actualizar Cacharro"; despierto.Checked = false; // lo que se eligió al instalar ya está puesto
            arranque.Checked = !Programa.EsPrueba && Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run", "Ultron", null) != null;
            string ajustes = Path.Combine(Programa.Datos, "cloud-keys.env");
            movil.Checked = !File.Exists(ajustes) || !Regex.IsMatch(File.ReadAllText(ajustes), @"(?m)^CACHARRO_REMOTO=0");
            if (!Programa.EsPrueba) Shown += delegate { Empezar(); };
        }
        if (Programa.EsPrueba)
        {
            StartPosition = FormStartPosition.Manual; Location = new Point(-3000, -3000); ShowInTaskbar = false;
            Shown += delegate { Foto("1-inicio"); clave.Text = Environment.GetEnvironmentVariable("CACHARRO_CLAVE") ?? ""; Empezar(); };
        }
    }

    protected override bool ShowWithoutActivation { get { return Programa.EsPrueba; } }
    void Pon(Label l, string t, int x, int y, int w, int h) { l.Text = t; l.SetBounds(x, y, w, h); l.UseMnemonic = false; l.AutoEllipsis = true; Controls.Add(l); }
    void Casilla(CheckBox c, string t, int y, bool si) { c.Text = t; c.Checked = si; c.SetBounds(30, y, 460, 28); Controls.Add(c); }
    static Stream Recurso(string n) { return Assembly.GetExecutingAssembly().GetManifestResourceStream(n); }
    static void Abre(string que) { try { Process.Start(que); } catch (Exception) { } }
    void Foto(string n)
    {
        if (!Programa.EsPrueba) return;
        Directory.CreateDirectory(Programa.Prueba);
        using (var b = new Bitmap(Width, Height)) { DrawToBitmap(b, new Rectangle(0, 0, Width, Height)); b.Save(Path.Combine(Programa.Prueba, n + ".png")); }
    }
    void Avanza()
    {
        if (!instalando) return;
        if (va < meta) va += Math.Max(0.0004, (meta - va) * 0.004); // sin quedarse nunca parada del todo
        relleno.Width = (int)(barra.Width * Math.Min(va, 1));
    }

    void Empezar()
    {
        string k = clave.Text.Trim();
        if (k.Length > 0 && !Regex.IsMatch(k, @"^[\w.\-]{20,200}$")) { detalle.Text = "Esa clave no parece completa. Cópiala entera de la página de Google."; detalle.ForeColor = Color.FromArgb(255, 190, 90); clave.Focus(); return; }
        if (!Environment.Is64BitOperatingSystem || Environment.OSVersion.Version.Major < 6 || (Environment.OSVersion.Version.Major == 6 && Environment.OSVersion.Version.Minor < 2)) { MessageBox.Show(this, "Cacharro necesita Windows 10 u 11 de 64 bits.", "Cacharro"); return; }
        var disco = new DriveInfo(Path.GetPathRoot(Programa.Datos));
        if (disco.AvailableFreeSpace < 5L << 30) { MessageBox.Show(this, "Hacen falta 5 GB libres en el disco " + disco.Name + " para instalarlo. Haz sitio y vuelve a intentarlo.", "Cacharro"); return; }
        foreach (var c in new Control[] { clavel, gratis, clave, arranque, movil, despierto, registro }) c.Visible = false;
        paso.Visible = barra.Visible = true; detalle.SetBounds(paso.Left, barra.Bottom + LogicalADpi(10), barra.Width, LogicalADpi(70)); detalle.ForeColor = Tenue; paso.ForeColor = Texto;
        boton.BackColor = Panel_; boton.ForeColor = Tenue; boton.Cursor = Cursors.Default; boton.Text = sola ? "Actualizando…" : "Instalando…"; fallo = ""; va = 0; meta = 0.04; instalando = true;
        Di("Copiando Cacharro", "Puedes seguir usando el ordenador mientras tanto.");
        bool a = arranque.Checked, m = movil.Checked, d = despierto.Checked;
        new Thread(delegate() { Instala(k, a, m, d); }) { IsBackground = true }.Start();
    }
    int LogicalADpi(int v) { using (var g = CreateGraphics()) return (int)(v * g.DpiX / 96); }
    void EnVentana(Action a) { try { if (IsHandleCreated && !IsDisposed) BeginInvoke(a); } catch (InvalidOperationException) { } }
    void Di(string p, string d) { if (p != null) paso.Text = p; if (d != null) detalle.Text = d; }

    void Instala(string k, bool a, bool m, bool d)
    {
        int salida = 1;
        try
        {
            File.WriteAllText(log, "Instalador de Cacharro " + DateTime.Now + "\r\n", Encoding.UTF8);
            Programa.Parar();
            Programa.Borrar(Path.Combine(Programa.Destino, "src")); // que no queden trozos de la versión anterior
            Directory.CreateDirectory(Programa.Destino);
            using (var z = new ZipArchive(Recurso("programa"), ZipArchiveMode.Read))
                foreach (var e in z.Entries)
                {
                    var f = Path.Combine(Programa.Destino, e.FullName.Replace('/', '\\')); Directory.CreateDirectory(Path.GetDirectoryName(f)); e.ExtractToFile(f, true);
                }
            var yo = Path.Combine(Programa.Destino, "Instalador.exe");
            if (!string.Equals(yo, Application.ExecutablePath, StringComparison.OrdinalIgnoreCase)) File.Copy(Application.ExecutablePath, yo, true);

            var p = Programa.PowerShell("-File \"" + Path.Combine(Programa.Destino, "instalar_cacharro.ps1") + "\" -Auto" + (Programa.EsPrueba ? " -Prueba" : ""));
            p.WorkingDirectory = Programa.Destino; p.RedirectStandardOutput = p.RedirectStandardError = true; p.StandardOutputEncoding = p.StandardErrorEncoding = Encoding.UTF8;
            p.EnvironmentVariables["CACHARRO_CLAVE"] = k; // no en la línea de órdenes, que la ven otros programas
            p.EnvironmentVariables["CACHARRO_ARRANQUE"] = a ? "1" : "0"; p.EnvironmentVariables["CACHARRO_MOVIL"] = m ? "1" : "0"; p.EnvironmentVariables["CACHARRO_DESPIERTO"] = d ? "1" : "0";
            if (sola) p.EnvironmentVariables["CACHARRO_ACTUALIZA"] = "1";
            if (Programa.EsPrueba) p.EnvironmentVariables["CACHARRO_PRUEBA"] = Programa.Datos;
            hijo = new Process { StartInfo = p };
            hijo.OutputDataReceived += delegate(object s, DataReceivedEventArgs e) { Linea(e.Data, k); };
            hijo.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e) { Linea(e.Data, k); };
            hijo.Start(); hijo.BeginOutputReadLine(); hijo.BeginErrorReadLine();
            while (!hijo.WaitForExit(500)) { }
            Thread.Sleep(300); salida = hijo.ExitCode;
            if (salida == 0 && !Programa.EsPrueba) Apunta(yo);
        }
        catch (Exception e) { Linea("ERROR " + e, k); fallo = e.Message; }
        EnVentana(delegate { Fin(salida == 0); });
    }

    static readonly Dictionary<string, string> Pasos = new Dictionary<string, string> {
        { "1", "Preparando Python" }, { "2", "Descargando lo que necesita" }, { "3", "Guardando tu clave" }, { "4", "Creando los accesos" }, { "5", "Ajustando el ordenador" }, { "6", "Permiso para el móvil" }, { "7", "Encendiendo Cacharro" } };
    static readonly double[] Hasta = { 0, 0.14, 0.93, 0.94, 0.95, 0.96, 0.98, 1 };

    void Linea(string t, string k)
    {
        if (string.IsNullOrEmpty(t)) return;
        if (k.Length > 0) t = t.Replace(k, "…");
        lock (cierre) { try { File.AppendAllText(log, t + "\r\n", Encoding.UTF8); } catch (IOException) { } }
        var m = Regex.Match(t, @"^==> (\d)/7");
        if (m.Success)
        {
            string n = m.Groups[1].Value; ultimoPaso = n;
            EnVentana(delegate { va = Math.Max(va, Hasta[int.Parse(n) - 1]); meta = Hasta[int.Parse(n)]; Di(Pasos[n], n == "2" ? "Es lo que más tarda: depende de tu internet. Puedes seguir usando el ordenador." : n == "6" ? "Si Windows te pregunta, pulsa «Sí»." : ""); if (n == "2") Foto("2-instalando"); });
            return;
        }
        m = Regex.Match(t, @"^\s*Downloading (?:https?://\S*/)?([A-Za-z0-9_.]+?)-\d\S*(?: \(([\d.]+ [kMG]B)\))?");
        if (m.Success) { string q = "Descargando " + m.Groups[1].Value + (m.Groups[2].Success ? " (" + m.Groups[2].Value + ")" : ""); EnVentana(delegate { Di(null, q + "\nPuedes seguir usando el ordenador."); }); }
        else if (t.StartsWith("Installing collected")) EnVentana(delegate { va = Math.Max(va, 0.6); Di("Instalándolo todo", "Aquí parece que se para unos minutos. Es normal."); });
        else if (t.StartsWith("Tarjeta NVIDIA")) EnVentana(delegate { va = Math.Max(va, 0.75); Di("Aprovechando tu tarjeta gráfica", "Descargando lo necesario para que te entienda más rápido."); });
    }

    void Fin(bool bien)
    {
        instalando = false; hijo = null; boton.BackColor = Cian; boton.ForeColor = Color.Black; boton.Cursor = Cursors.Hand;
        if (bien)
        {
            hecho = true; relleno.Width = barra.Width; boton.Text = "Abrir Cacharro";
            Di("¡Listo!", "Espera un par de minutos la primera vez y di: «Oye Cacharro, ¿qué hora es?»\nLo tienes en el escritorio y en el menú Inicio.");
        }
        else
        {
            paso.ForeColor = Color.FromArgb(255, 120, 120); boton.Text = "Volver a intentarlo"; registro.Visible = true;
            Di(sola ? "No se ha podido actualizar" : "No se ha podido instalar", (ultimoPaso == "1" || ultimoPaso == "2" ? "Comprueba que tienes internet y vuelve a intentarlo. Lo ya descargado se aprovecha." : "Vuelve a intentarlo.") + (fallo == "" ? "" : "\n" + fallo));
        }
        Foto(bien ? "3-listo" : "3-fallo");
        if (Programa.EsPrueba) { Environment.ExitCode = bien ? 0 : 1; Close(); }
        else if (bien && sola) { AbrirCacharro(); Close(); }
    }

    /// Para que salga en «Aplicaciones instaladas» y se pueda quitar desde ahí.
    static void Apunta(string yo)
    {
        using (var r = Registry.CurrentUser.CreateSubKey(Programa.Registro))
        {
            r.SetValue("DisplayName", "Cacharro"); r.SetValue("DisplayVersion", Version_()); r.SetValue("Publisher", "Tonyonoexiste"); r.SetValue("URLInfoAbout", "https://github.com/Tonyonoexiste/cacharro"); r.SetValue("DisplayIcon", yo); r.SetValue("InstallLocation", Programa.Destino);
            r.SetValue("UninstallString", "\"" + yo + "\" /desinstalar"); r.SetValue("NoModify", 1); r.SetValue("NoRepair", 1); r.SetValue("EstimatedSize", 2 << 20);
        }
    }
    static string Version_()
    {
        var m = Regex.Match(File.ReadAllText(Path.Combine(Programa.Destino, @"src\ultron\cacharro_version.json")), "\"version\": \"([\\d.]+)\"");
        return m.Success ? m.Groups[1].Value : "1";
    }
    static void AbrirCacharro()
    {
        var p = new ProcessStartInfo(Path.Combine(Programa.Datos, @"venv\Scripts\pythonw.exe"), "-m ultron.ultron_desktop --open"); p.WorkingDirectory = Programa.Destino; p.UseShellExecute = false; Process.Start(p);
    }
    void Cerrando(object s, FormClosingEventArgs e)
    {
        if (!instalando) return;
        if (e.CloseReason == CloseReason.UserClosing && MessageBox.Show(this, "Cacharro se está instalando. ¿Dejarlo a medias?", "Cacharro", MessageBoxButtons.YesNo, MessageBoxIcon.Warning) != DialogResult.Yes) { e.Cancel = true; return; }
        try { if (hijo != null) { var t = new ProcessStartInfo("taskkill.exe", "/t /f /pid " + hijo.Id); t.UseShellExecute = false; t.CreateNoWindow = true; Process.Start(t).WaitForExit(5000); } } catch (Exception) { }
    }
}
