OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(3*pi/2) q0,q1; }
gate mcphase_135047024834512(param0) q0,q1 { cp(pi/4) q0,q1; }
qreg q[4];
h q[0];
mcphase(3*pi/2) q[2],q[0];
h q[0];
h q[0];
cx q[3],q[2];
mcphase(3*pi/2) q[2],q[0];
h q[0];
csx q[3],q[0];
cx q[0],q[1];
cx q[0],q[3];
cx q[1],q[2];
mcphase_135047024834512(pi/4) q[3],q[0];
cx q[3],q[0];
cx q[2],q[0];
