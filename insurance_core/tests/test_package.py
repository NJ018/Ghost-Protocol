import insurance_core


def test_package_imports_and_finds_its_data_folder():
    assert insurance_core.DATA_DIR.name == "data"
    assert insurance_core.DATA_DIR.is_dir()
