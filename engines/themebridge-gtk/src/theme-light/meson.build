# Configure our index.theme file
light_conf_data = configuration_data()
light_conf_data.set('ThemeName', meson.project_name())
light_conf_data.set('VariantThemeName', meson.project_name())
theme_index = configure_file(input: '../index.theme.in', output: 'index.theme.light', configuration: light_conf_data)
install_data(theme_index, install_dir: theme_dir, rename: 'index.theme')

# Make sure we have depend files so ninja can detect changes
sass_path = '../sass'
sass_depend_files = run_command(
  'find',
  sass_path,
  '-name', '*.scss',
  check : true
).stdout().split()

# Compile the CSS
gtk_light_css_target = custom_target('generate_gtk_light_css',
  input: '../sass/gtk.scss',
  output: 'gtk.css',
  command: [sass, sass_args, '@INPUT@', '@OUTPUT@'],
  build_by_default: true,
  install: true,
  install_dir: gtk3_dir,
  depend_files: sass_depend_files + [accent]
)

gtk_light_dark_css_target = custom_target('generate_gtk_light_dark_css',
  input: '../sass/gtk-dark.scss',
  output: 'gtk-dark.css',
  command: [sass, sass_args, '@INPUT@', '@OUTPUT@'],
  build_by_default: true,
  install: true,
  install_dir: gtk3_dir,
  depend_files: sass_depend_files + [accent]
)

# GTK4

gtk4_asset_dir = join_paths(gtk4_dir, 'assets')

gtk4_assets = [
  '../assets/bullet-symbolic.svg',
  '../assets/check-symbolic.svg',
  '../assets/dash-symbolic.svg',
  '../assets/devel-symbolic.svg',
]

gtk4_css = [
  'gtk4/gtk.css',
  'gtk4/gtk-dark.css',
  'gtk4/libadwaita.css',
  'gtk4/tokens.css',
  'gtk4/accent-widgets.css',
  'gtk4/profile.css',
  'gtk4/surfaces.css',
  'gtk4/relaxed.css',
  'gtk4/tinted.css',
]

libadwaita_tweaks_target = custom_target('generate_libadwaita_tweaks_css',
  input: '../sass/gtk4/libadwaita-tweaks.scss',
  output: 'libadwaita-tweaks.css',
  command: [sass, sass_args, '@INPUT@', '@OUTPUT@'],
  build_by_default: true,
  install: true,
  install_dir: gtk4_dir,
  depend_files: sass_depend_files + [accent]
)

install_data(gtk4_css, install_dir: gtk4_dir)
install_data(gtk4_assets, install_dir: gtk4_asset_dir)

# Misc
install_subdir('../assets', install_dir : gtk3_dir, strip_directory : false)
install_data(['thumbnail-light.png'], install_dir: gtk3_dir, rename: ['thumbnail.png'])
