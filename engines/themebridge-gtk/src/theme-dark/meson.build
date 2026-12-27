# Configure our index.theme file
dark_conf_data = configuration_data()
dark_conf_data.set('ThemeName', meson.project_name())
dark_conf_data.set('VariantThemeName', meson.project_name() + '-dark')
theme_index = configure_file(input: '../index.theme.in', output: 'index.theme.dark', configuration: dark_conf_data)
install_data(theme_index, install_dir: theme_dir_dark, rename: 'index.theme')

# Make sure we have depend files so ninja can detect changes
sass_path = '../sass'
sass_depend_files = run_command(
  'find',
  sass_path,
  '-name', '*.scss',
  check : true
).stdout().split()

# Compile the CSS
gtk_dark_css_target = custom_target('generate_gtk_dark_css',
  input: '../sass/gtk-dark.scss',
  output: 'gtk.css',
  command: [sass, sass_args, '@INPUT@', '@OUTPUT@'],
  build_by_default: true,
  install: true,
  install_dir: gtk3_dir_dark,
  depend_files: sass_depend_files + [accent]
)

gtk_dark_dark_css_target = custom_target('generate_gtk_dark_dark_css',
  input: '../sass/gtk-dark.scss',
  output: 'gtk-dark.css',
  command: [sass, sass_args, '@INPUT@', '@OUTPUT@'],
  build_by_default: true,
  install: true,
  install_dir: gtk3_dir_dark,
  depend_files: sass_depend_files + [accent]
)

# GTK4

gtk4_asset_dir = join_paths(gtk4_dir_dark, 'assets')

gtk4_assets = [
  '../assets/bullet-symbolic.svg',
  '../assets/check-symbolic.svg',
  '../assets/dash-symbolic.svg',
  '../assets/devel-symbolic.svg',
]

gtk4_css = [
  '../theme-light/gtk4/gtk.css',
  '../theme-light/gtk4/gtk-dark.css',
  '../theme-light/gtk4/libadwaita.css',
  '../theme-light/gtk4/tokens.css',
  '../theme-light/gtk4/accent-widgets.css',
  '../theme-light/gtk4/profile.css',
  '../theme-light/gtk4/surfaces.css',
  '../theme-light/gtk4/relaxed.css',
  '../theme-light/gtk4/tinted.css',
]

libadwaita_tweaks_target = custom_target('generate_libadwaita_tweaks_css',
  input: '../sass/gtk4/libadwaita-tweaks.scss',
  output: 'libadwaita-tweaks.css',
  command: [sass, sass_args, '@INPUT@', '@OUTPUT@'],
  build_by_default: true,
  install: true,
  install_dir: gtk4_dir_dark,
  depend_files: sass_depend_files + [accent]
)

install_data(gtk4_css, install_dir: gtk4_dir_dark)
install_data(gtk4_assets, install_dir: gtk4_asset_dir)

# Misc
install_subdir('../assets', install_dir : gtk3_dir_dark, strip_directory : false)
install_data(['thumbnail-dark.png'], install_dir: gtk3_dir_dark, rename: ['thumbnail.png'])
