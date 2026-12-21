#include "openvr_driver.h"
#include <algorithm>
#include <cstring>
#include <cstdio>

extern "C" {
struct GearFrame { double orientation[4]; float touch[2]; unsigned int buttons; };
bool gearvr_open_bridge();
void gearvr_close_bridge();
bool gearvr_read_pose(GearFrame *frame);
}

namespace {
constexpr const char *serial = "GEARVR-ORIENTATION-001";
constexpr const char *buttons[] = {"/input/trigger/click", "/input/grip/click",
    "/input/application_menu/click", "/input/trackpad/click", "/input/a/click",
    "/input/b/click", "/input/trackpad/touch"};

class Controller final : public vr::ITrackedDeviceServerDriver {
    uint32_t id = vr::k_unTrackedDeviceIndexInvalid;
    vr::VRInputComponentHandle_t handles[7]{}, x{}, y{}, trigger{};
    vr::DriverPose_t pose{};
public:
    vr::EVRInitError Activate(uint32_t index) override {
        id = index;
        auto container = vr::VRProperties()->TrackedDeviceToPropertyContainer(id);
        auto props = vr::VRProperties();
        props->SetStringProperty(container, vr::Prop_TrackingSystemName_String, "gearvr");
        props->SetStringProperty(container, vr::Prop_ManufacturerName_String, "Gear VR Control Center");
        props->SetStringProperty(container, vr::Prop_ModelNumber_String, "Gear VR Orientation Controller");
        props->SetStringProperty(container, vr::Prop_SerialNumber_String, serial);
        props->SetStringProperty(container, vr::Prop_ControllerType_String, "gearvr");
        props->SetStringProperty(container, vr::Prop_InputProfilePath_String, "{gearvr}/input/gearvr_profile.json");
        props->SetInt32Property(container, vr::Prop_ControllerRoleHint_Int32, vr::TrackedControllerRole_RightHand);
        props->SetBoolProperty(container, vr::Prop_DeviceIsWireless_Bool, true);
        auto input = vr::VRDriverInput();
        for (size_t i=0; i<7; ++i) input->CreateBooleanComponent(container, buttons[i], &handles[i]);
        input->CreateScalarComponent(container, "/input/trackpad/x", &x, vr::VRScalarType_Absolute, vr::VRScalarUnits_NormalizedTwoSided);
        input->CreateScalarComponent(container, "/input/trackpad/y", &y, vr::VRScalarType_Absolute, vr::VRScalarUnits_NormalizedTwoSided);
        input->CreateScalarComponent(container, "/input/trigger/value", &trigger, vr::VRScalarType_Absolute, vr::VRScalarUnits_NormalizedOneSided);
        return vr::VRInitError_None;
    }
    void Deactivate() override { id = vr::k_unTrackedDeviceIndexInvalid; }
    void EnterStandby() override {}
    void *GetComponent(const char *) override { return nullptr; }
    void DebugRequest(const char *, char *response, uint32_t size) override { if (size) response[0] = 0; }
    vr::DriverPose_t GetPose() override { return pose; }
    void update(const GearFrame &frame, bool valid) {
        if (id == vr::k_unTrackedDeviceIndexInvalid) return;
        pose = {};
        pose.qWorldFromDriverRotation.w = 1;
        pose.qDriverFromHeadRotation.w = 1;
        pose.qRotation = {frame.orientation[0], frame.orientation[1], frame.orientation[2], frame.orientation[3]};
        // A head-relative arm offset is simulated when the HMD pose is available.
        // Raw poses from different drivers may use different tracking spaces.
        vr::TrackedDevicePose_t hmd{};
        vr::VRServerDriverHost()->GetRawTrackedDevicePoses(0, &hmd, 1);
        if (hmd.bPoseIsValid) {
            const auto &m = hmd.mDeviceToAbsoluteTracking.m;
            const double offset[3] = {0.23, -0.30, -0.45};
            for (int i=0; i<3; ++i) {
                pose.vecPosition[i] = m[i][3];
                for (int j=0; j<3; ++j) pose.vecPosition[i] += m[i][j] * offset[j];
            }
        } else {
            pose.vecPosition[0] = 0.23;
            pose.vecPosition[1] = 1.2;
            pose.vecPosition[2] = -0.45;
        }
        pose.result = valid ? vr::TrackingResult_Fallback_RotationOnly : vr::TrackingResult_Uninitialized;
        pose.willDriftInYaw = true;
        pose.deviceIsConnected = valid;
        pose.poseIsValid = valid;
        auto input = vr::VRDriverInput();
        for (size_t i=0; i<7; ++i) if (handles[i]) input->UpdateBooleanComponent(handles[i], valid && (frame.buttons & (1u << i)), 0);
        if (x) input->UpdateScalarComponent(x, valid ? frame.touch[0] : 0, 0);
        if (y) input->UpdateScalarComponent(y, valid ? frame.touch[1] : 0, 0);
        if (trigger) input->UpdateScalarComponent(trigger, valid && (frame.buttons & 1) ? 1.f : 0.f, 0);
        vr::VRServerDriverHost()->TrackedDevicePoseUpdated(id, pose, sizeof(pose));
    }
};
class Provider final : public vr::IServerTrackedDeviceProvider {
    Controller controller;
public:
    vr::EVRInitError Init(vr::IVRDriverContext *context) override {
        VR_INIT_SERVER_DRIVER_CONTEXT(context);
        if (!gearvr_open_bridge()) { VR_CLEANUP_SERVER_DRIVER_CONTEXT(); return vr::VRInitError_Driver_Failed; }
        if (!vr::VRServerDriverHost()->TrackedDeviceAdded(serial, vr::TrackedDeviceClass_Controller, &controller)) {
            gearvr_close_bridge(); VR_CLEANUP_SERVER_DRIVER_CONTEXT(); return vr::VRInitError_Driver_Failed;
        }
        return vr::VRInitError_None;
    }
    void Cleanup() override { gearvr_close_bridge(); VR_CLEANUP_SERVER_DRIVER_CONTEXT(); }
    const char * const *GetInterfaceVersions() override { return vr::k_InterfaceVersions; }
    void RunFrame() override {
        GearFrame frame{}; frame.orientation[0] = 1;
        bool valid = gearvr_read_pose(&frame);
        controller.update(frame, valid);
    }
    bool ShouldBlockStandbyMode() override { return false; }
    void EnterStandby() override {}
    void LeaveStandby() override {}
};
Provider provider;
}
extern "C" void *gearvr_factory(const char *name, int *code) {
    if (name && std::strcmp(name, vr::IServerTrackedDeviceProvider_Version) == 0) return &provider;
    if (code) *code = vr::VRInitError_Init_InterfaceNotFound;
    return nullptr;
}
