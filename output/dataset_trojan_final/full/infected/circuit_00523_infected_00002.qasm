OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(pi/4) q0,q1; }
gate mcphase_135046782459024(param0) q0,q1 { cp(3*pi/2) q0,q1; }
qreg q[3];
csx q[2],q[0];
mcphase(pi/4) q[2],q[0];
csx q[1],q[0];
h q[0];
cx q[2],q[1];
mcphase_135046782459024(3*pi/2) q[1],q[0];
h q[0];
cx q[2],q[1];
