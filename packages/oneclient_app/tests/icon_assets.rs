#[test]
fn window_icon_png_decodes_with_runtime_image_codec() {
    let decoded = image::load_from_memory_with_format(
        include_bytes!("../icons/128x128.png"),
        image::ImageFormat::Png,
    )
    .expect("the embedded 128x128 window icon must decode before startup");

    assert_eq!((decoded.width(), decoded.height()), (128, 128));
}

#[test]
fn small_app_icon_png_decodes_with_runtime_image_codec() {
    let decoded = image::load_from_memory_with_format(
        include_bytes!("../icons/64x64.png"),
        image::ImageFormat::Png,
    )
    .expect("the embedded 64x64 app icon must decode before packaging");

    assert_eq!((decoded.width(), decoded.height()), (64, 64));
}
